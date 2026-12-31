"""A chat whose folder was renamed or deleted says so, the same way for
every agent: which folder, and to put it back. It used to say "turn status
is uncertain" (Codex), "not a whole drive" (Copilot) or only that the
folder didn't exist (Claude)."""
import threading

import pytest

from thechatplace.missing_folder import MISSING_FOLDER, missing_folder_text


def said_right(text, folder):
    assert text == missing_folder_text(folder)
    assert text.startswith(MISSING_FOLDER) and text.endswith(str(folder))
    assert 'put it back' in text


def test_the_words_name_the_folder_and_what_to_do(tmp_path):
    folder = str(tmp_path / 'gone')
    text = missing_folder_text(folder)
    assert text.endswith('Missing folder: ' + folder)
    assert 'renamed or moved' in text and 'put it back where it was' in text
    assert 'No message was sent.' in text


def test_a_claude_turn_in_a_missing_folder(tmp_path):
    from thechatplace.claude_cli import TurnRunner
    folder = tmp_path / 'gone'
    events, done = [], threading.Event()
    runner = TurnRunner(['claude'], str(folder), 'hi', lambda e: (events.append(e), done.set()),
                        popen=lambda *a, **k: pytest.fail('must not start'), env={})
    runner.start()
    assert done.wait(5)
    assert events[0].kind == 'failed'
    said_right(events[0].text, folder)


def test_a_copilot_chat_in_a_missing_folder(tmp_path):
    from thechatplace.providers.copilot_runtime import CopilotChatError, _check_folder
    folder = tmp_path / 'gone'
    with pytest.raises(CopilotChatError) as refused:
        _check_folder(str(folder))
    said_right(str(refused.value), folder)


def test_a_copilot_chat_whose_long_folder_is_gone_still_names_it(tmp_path):
    # Copilot's words are said only up to 1000 characters, but a long path
    # (Windows allows them) must still be said rather than "turn status is
    # uncertain".
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.copilot_runtime import CopilotChatError, _check_folder
    folder = tmp_path / ('deep' * 250)
    with pytest.raises(CopilotChatError) as refused:
        _check_folder(str(folder))
    said_right(safe_reason(refused.value), folder)


def link_to_a_folder_then_delete_it(tmp_path):
    """A project that's a junction (Windows) or symlink to a folder, the
    folder then deleted: the link is left, pointing nowhere."""
    import os, sys
    target = tmp_path / 'target'; target.mkdir()
    link = tmp_path / 'Project'
    if sys.platform == 'win32':
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    target.rmdir()
    assert os.path.lexists(link) and not os.path.exists(link)
    return link


def test_a_link_whose_folder_was_deleted_counts_as_missing(tmp_path):
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_policy import refuse_missing_folders
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    link = link_to_a_folder_then_delete_it(tmp_path)
    with pytest.raises(CodexTurnRejected) as refused:
        refuse_missing_folders((str(link),))
    said_right(safe_reason(refused.value), link)


def test_a_copilot_chat_whose_link_points_nowhere_names_it(tmp_path):
    from thechatplace.providers.copilot_runtime import CopilotChatError, _check_folder
    link = link_to_a_folder_then_delete_it(tmp_path)
    with pytest.raises(CopilotChatError) as refused:
        _check_folder(str(link))
    said_right(str(refused.value), link)


@pytest.mark.parametrize('agent', ['copilot', 'codex'])
def test_the_missing_folder_is_never_written_to_the_log_bug_reports_include(tmp_path, agent):
    # Bug reports promise never to hold your folders: said, never logged.
    from thechatplace import platform_paths
    from thechatplace.codex_diagnostics import record_failure
    folder = tmp_path / 'Secret project'
    if agent == 'copilot':
        from thechatplace.providers.copilot_runtime import CopilotChatError, _check_folder
        with pytest.raises(CopilotChatError) as refused:
            _check_folder(str(folder))
    else:
        from thechatplace.providers.codex_policy import refuse_missing_folders
        from thechatplace.providers.codex_rpc import CodexTurnRejected
        with pytest.raises(CodexTurnRejected) as refused:
            refuse_missing_folders((str(folder),))
    record_failure(refused.value)
    logged = platform_paths.codex_diagnostic_path().read_text(encoding='utf-8')
    assert logged and 'Secret project' not in logged and str(tmp_path) not in logged


def test_a_new_copilot_chat_in_a_missing_folder_says_what_new_session_does(tmp_path):
    # Not "put it back": the chat never had that folder. New Session's own words.
    from thechatplace.providers.copilot_runtime import CopilotChatError, CopilotChatRuntime
    runtime = CopilotChatRuntime.__new__(CopilotChatRuntime)
    with pytest.raises(CopilotChatError) as refused:
        runtime.create(str(tmp_path / 'gone'))
    assert str(refused.value) == "That folder doesn't exist. Choose an existing folder."


def test_copilot_still_refuses_a_whole_drive_as_before():
    from thechatplace.providers.copilot_runtime import CopilotChatError, _check_folder
    with pytest.raises(CopilotChatError, match='not a whole drive'):
        _check_folder('C:\\' if __import__('sys').platform == 'win32' else '/')


def codex_record(folder, sandbox):
    from thechatplace.own_store import OwnSession
    options = {'sandbox': sandbox}
    if sandbox == 'workspace-write':
        options['workspace_root'] = str(folder.resolve())
    return OwnSession('owned', 'Owned', str(folder), provider='codex', provider_options=options)


@pytest.mark.parametrize('sandbox', ['workspace-write', 'read-only'])
def test_a_codex_chat_is_refused_before_codex_is_asked(tmp_path, sandbox):
    # Read-only too: Codex works in that folder, so nothing useful can run
    # there, and asking first gave Codex's own, less helpful, words.
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_owned import CodexOwnedThreads
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    folder = tmp_path / 'Project'; folder.mkdir()
    record = codex_record(folder, sandbox)
    folder.rmdir()
    class Untouched:
        provider_id = 'codex'
        def request(self, *args):
            pytest.fail('A missing folder must be refused before Codex is asked')
    with pytest.raises(CodexTurnRejected) as refused:
        CodexOwnedThreads(Untouched()).resume(record)
    said_right(safe_reason(refused.value), folder)
    said_right(str(refused.value), folder)


def read_only_chat_whose_folder_went(tmp_path):
    """A loaded read-only chat, as the window has it open, then its folder gone."""
    from dataclasses import replace
    from test_codex_execution import runtime_connection
    folder = tmp_path / 'project'; folder.mkdir()
    connection, proof, params = runtime_connection()
    proof = replace(proof, cwd=str(folder))
    connection._accept_owned_thread(proof)
    params.update(cwd=str(folder))
    folder.rmdir()
    return connection, proof, params, folder


def test_a_read_only_codex_send_after_the_folder_goes_names_it(tmp_path):
    # The chat was open when the folder went: the send is refused, before
    # Codex is asked, as one that can change files is.
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    connection, _, params, folder = read_only_chat_whose_folder_went(tmp_path)
    connection.request = lambda *args: pytest.fail('A missing folder must fail before Codex is asked')
    with pytest.raises(CodexTurnRejected) as refused:
        connection._verify_turn_route(params)
    said_right(safe_reason(refused.value), folder)


def test_the_folder_check_doesnt_stop_a_read_only_chat_ending_its_terminals(tmp_path):
    # Listing or ending background terminals goes through verify_workspace,
    # and this change mustn't refuse them for a missing folder: they may be
    # running still. Only that check is tested here; the rest of their path
    # (account and route checks) is as it was before.
    _, proof, _, _ = read_only_chat_whose_folder_went(tmp_path)
    proof.policy.verify_workspace(proof.cwd)


def test_making_a_chat_whose_folder_is_gone_read_only_is_refused_plainly(tmp_path):
    # Read-only doesn't help a chat with no folder, so it's said, not tried.
    from test_codex_runtime import policy_runtime
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    folder = tmp_path / 'project'; folder.mkdir()
    service, connection, record = policy_runtime(folder)
    try:
        change = service.prepare_policy(record, 'workspace-write', 'on-request')
        record = change.record()
        service.finish_policy(change, True)
        folder.rmdir()
        with pytest.raises(CodexTurnRejected) as refused:
            service.prepare_policy(record, 'read-only', 'on-request')
        said_right(safe_reason(refused.value), folder.resolve())
    finally:
        service.close()


@pytest.mark.parametrize('sandbox', ['read-only', 'workspace-write'])
def test_copying_a_chat_whose_folder_is_gone_names_the_folder(tmp_path, sandbox):
    # Not "couldn't confirm" or "a folder moved": the same words as opening it.
    from test_codex_copies import _service
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    folder = tmp_path / 'project'; folder.mkdir()
    service, connection, record, _ = _service(folder)
    try:
        if sandbox == 'workspace-write':
            change = service.prepare_policy(record, 'workspace-write', 'on-request')
            record = change.record()
            service.finish_policy(change, True)
        folder.rmdir()
        with pytest.raises(CodexTurnRejected) as refused:
            service.fork_at(record.to_info(), 'Copy', 'native-turn', own=record)
        said_right(safe_reason(refused.value), folder.resolve())
        assert not any(m == 'thread/fork' for m, _ in connection.calls)
    finally:
        service.close()


def test_a_read_only_codex_chat_whose_folder_is_there_keeps_codexs_own_failure(tmp_path):
    from thechatplace.providers.codex_owned import CodexOwnedThreads
    from thechatplace.providers.codex_rpc import CodexRpcError, CodexTurnRejected
    folder = tmp_path / 'Project'; folder.mkdir()
    class Failing:
        provider_id = 'codex'
        def request(self, *args):
            raise CodexRpcError('Codex request failed')
    with pytest.raises(CodexRpcError, match='Codex request failed') as refused:
        CodexOwnedThreads(Failing()).resume(codex_record(folder, 'read-only'))
    assert type(refused.value) is not CodexTurnRejected

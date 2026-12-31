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


def test_a_codex_chat_that_can_change_files_is_refused_before_codex_is_asked(tmp_path):
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_owned import CodexOwnedThreads
    from thechatplace.providers.codex_rpc import CodexTurnRejected
    folder = tmp_path / 'Project'; folder.mkdir()
    record = codex_record(folder, 'workspace-write')
    folder.rmdir()
    class Untouched:
        provider_id = 'codex'
        def request(self, *args):
            pytest.fail('A missing folder must be refused before Codex is asked')
    with pytest.raises(CodexTurnRejected) as refused:
        CodexOwnedThreads(Untouched()).resume(record)
    said_right(safe_reason(refused.value), folder)
    said_right(str(refused.value), folder)


def test_a_read_only_codex_chat_that_fails_to_reopen_names_its_missing_folder(tmp_path):
    # Codex is still asked (it may manage without the folder), but when the
    # reopen fails and the folder is gone, that's what's said, not "turn
    # status is uncertain".
    from thechatplace.codex_diagnostics import safe_reason
    from thechatplace.providers.codex_owned import CodexOwnedThreads
    from thechatplace.providers.codex_rpc import CodexRpcError, CodexTurnRejected
    folder = tmp_path / 'Project'; folder.mkdir()
    record = codex_record(folder, 'read-only')
    folder.rmdir()
    class Failing:
        provider_id = 'codex'
        def request(self, *args):
            raise CodexRpcError('Codex request failed')
    with pytest.raises(CodexTurnRejected) as refused:
        CodexOwnedThreads(Failing()).resume(record)
    said_right(safe_reason(refused.value), folder)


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

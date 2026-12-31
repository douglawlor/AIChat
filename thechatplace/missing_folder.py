"""What a chat says when its folder was renamed or deleted, the same for
every agent. A chat is bound to the folder it was started in: Claude Code
and Copilot run there, and a Codex chat's permission to change files names
that exact folder. So nothing follows a renamed folder on its own; putting
it back is what makes the chat work again. It used to read as "turn status
is uncertain" (Codex) or "not a whole drive" (Copilot)."""

#: Said as is, then the folder. Codex keeps this as its refusal's fixed
#: reason (codex_rpc.CodexTurnRejected), so it holds no path.
MISSING_FOLDER = ("A folder this chat works in doesn't exist any more. If it was renamed or "
                  "moved, put it back where it was, then try again. No message was sent.")


def missing_folder_text(folder: str) -> str:
    """The whole message, naming ``folder``: last, so it's heard after what
    to do, however long it is."""
    return f"{MISSING_FOLDER} Missing folder: {folder}"

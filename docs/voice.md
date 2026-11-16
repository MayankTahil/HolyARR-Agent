# Agent Voice (separate client repository)

The maintained Mac app and full voice UX documentation are now in private
[MayankTahil/agent-voice](https://github.com/MayankTahil/agent-voice), on main.
See its [installation](https://github.com/MayankTahil/agent-voice/blob/main/docs/install.md)
and [voice guide](https://github.com/MayankTahil/agent-voice/blob/main/docs/voice.md).

This backend retains the client API and a compatibility launcher:
`./agent voice --client-repo /path/to/agent-voice`. The launcher uses an explicitly
selected trusted local checkout; it never clones or installs code automatically.
No client source, models or user history are maintained in this backend tree.
Backend response_instructions, conversation_summary, notifications and
provider_auth_v1 contracts remain unchanged. This split does not redeploy services,
replace the installed app, migrate credentials or delete state.

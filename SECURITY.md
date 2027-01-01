# Security policy

## Reporting a vulnerability

Do not open a public issue. Report it privately with GitHub's *Report a vulnerability* button on the Security tab of this repository (private security advisories). If that is not possible, open an issue that only asks how to reach the maintainer, without the details.

Please say:
- what you saw and how to reproduce it, with the smallest file that shows it;
- which version or commit you used (`rfsolve --version` prints it);
- what you think an attacker could do with it.

This is the work of one person, so an answer can take some days. A fix gets a note in [`CHANGELOG.md`](CHANGELOG.md). We credit the reporter unless they ask us not to.

## What counts

- Anything that makes `rfsolve` write, delete or send files outside the folders the user chose, or run a program the user did not ask for.
- Anything that sends data over the network without the user asking (`rfsolve update` checks for new versions; it can be switched off with `rfsolve update --off`).
- Anything that leaks credentials, keys or private host names into a file, a log or a shared result.

## Supported versions

Until the first release, only the latest commit of `main` is supported.

# Fish

Fish (`fish`) is a small, dependency-free terminal editor designed
around screen-reader feedback. With its optional NVDA Controller Client, it
sends navigation feedback directly to NVDA speech and braille instead of
depending on terminal cursor heuristics. When that integration is unavailable,
it falls back to ordinary terminal output.

Speech is terse by default. Up and Down read the destination visual row's text;
Left and Right read only the current character. Typed characters are echoed
alone. Space reads the completed word followed by `space`, and Backspace or
Delete reads only what was removed. Line and column status is not added to
normal speech. Blank rows are announced as `blank`.

Long lines soft-wrap and reflow with the terminal width: Up and Down traverse
visual rows, but wrapping never changes the file. Fish prefers word boundaries
like VS Code and falls back to a hard boundary only when a single token is wider
than the terminal.

## Run

Python 3.10 or newer is required. No packages need installing.
Fish preserves UTF-8 BOMs and the existing LF or CRLF line-ending convention.

```sh
git clone https://github.com/SyfertFoundry/fish.git
cd fish
chmod +x fish
./fish notes.txt
# or
python3 -m fish_editor notes.txt
```

To make `fish` available on your PATH on Linux, macOS, or WSL, create a
symlink from a directory on your PATH:

```sh
mkdir -p ~/.local/bin
ln -s "$(pwd)/fish" ~/.local/bin/fish
```

On native Windows, add the cloned repository to your PATH and use `fish.cmd`.
Both launchers accept the file as the first argument. Relative paths are
resolved from the shell's current directory, while absolute WSL and Windows
paths work in their respective shells.

### Reliable NVDA output

For native Windows or WSL use the official NVDA Controller Client. From
PowerShell, run this once from the Fish workspace:

```powershell
powershell -ExecutionPolicy Bypass -File .\windows\install_nvda_controller.ps1
```

Then close and reopen Fish. Native Windows loads the controller DLL directly.
WSL starts one persistent Windows helper and sends it announcements over a
private pipe, so arrow-key feedback does not incur a process launch. Fish
cancels the previous Fish announcement before speaking the latest one and also
sends the same message to an attached braille display. If NVDA is not running
or the controller cannot be loaded, Fish uses readable terminal lines instead.

To test the complete WSL-to-NVDA handshake and one acknowledged speech request:

```sh
fish --diagnose-accessibility
```

The report names the active backend, describes connection failures, and shows
the last NVDA result. During editing, F3 speaks the backend and last delivery.
Fish also appends transport-only records to `/tmp/fish-accessibility.log` for
startup, typing, arrows, and Backspace. It records event names, NVDA result
codes, and latency, but never document content.

If the report says `WSL interop handlers: none` and Windows executables fail
with `Exec format error`, install Fish's small systemd repair service:

```sh
sh windows/install_wsl_interop.sh
```

The service restores the standard `WSLInterop` binary handler after WSL boots.
It is needed only on distributions where WSL's handler is missing and Ubuntu's
`systemd-binfmt.service` is skipped due to `ConditionVirtualization=!wsl`.

After installing that service, restore an interop handler that has been wiped
without remembering the systemd command:

```sh
fish interop
```

Fish does nothing privileged when the handler is already active. If it is
missing, Fish asks for sudo, restarts only `fish-wsl-interop.service`, verifies
the handler, and announces `WSL interop restored` through NVDA.

Fish runs natively in Windows Console/Windows Terminal and in ANSI terminals on
Linux, macOS, and WSL. The Windows backend reads Console key events directly so
Ctrl/Shift selection modifiers remain available to NVDA users. The terminal owns the system clipboard, so
the editor always maintains an internal clipboard. Ctrl+C also publishes a
selection to the system clipboard on terminals supporting OSC 52. Use the
terminal's system-paste binding (normally Ctrl+Shift+V) to paste external text;
bracketed paste makes a multiline paste one announced operation.

## Keybindings

| Action | Binding | NVDA feedback |
| --- | --- | --- |
| Move by character | Left / Right | Character crossed by the caret |
| Previous/next visual wrapped row | Up / Down | Complete destination visual row |
| Previous/next word | Ctrl+Left / Ctrl+Right | Complete destination word |
| Previous/next paragraph edge | Ctrl+Up / Ctrl+Down | Complete destination paragraph |
| Start/end of line | Home / End | `start of line` / `end of line` |
| Top/bottom of file | Ctrl+Home / Ctrl+End | First/last visual row |
| Select | Shift plus any movement key | Selected text or destination row |
| Select all | Ctrl+A | `all selected` |
| Copy / cut / internal paste | Ctrl+C / Ctrl+X / Ctrl+V | `copied`, `cut`, or `pasted` |
| Paste from system clipboard | Ctrl+Shift+V (terminal binding) | One `pasted` announcement |
| Save | Ctrl+S | `saved` or the save error |
| Discard changes and quit | Ctrl+Q twice | Warning, then `changes discarded. closed` |
| Read key help | F1 | Complete help text through the controller |
| Toggle terse line numbers | F2 | New line-number state |
| Controller status | F3 | Backend and previous acknowledged delivery |

Ctrl+Q quits immediately when there are no changes. With unsaved changes, the
first press gives an audible warning; the second confirms discard. Ctrl+S
cancels that pending discard by saving.

At a block edge, pressing Ctrl+Up or Ctrl+Down again moves to the corresponding
edge of the previous or next block. Shift can be added to these and all other
movement bindings to select through the destination.

## Accessibility notes

- Up/Down speak complete word-aware visual rows, without cursor markers or
  arbitrary mid-word context cropping.
- Left/Right speak one character. Punctuation and symbols are named using their
  Unicode names so the result does not depend on NVDA's punctuation setting.
- Typing speaks the character itself. Space speaks the preceding word and then
  `space`; Backspace and Delete speak only removed text.
- F2 toggles line-number prefixes for vertical movement. With it enabled, a
  line is announced tersely as `1, content`.
- Tabs are spoken as `tab`; control characters are rendered as safe Unicode
  labels rather than being sent to the terminal.
- Direct NVDA output avoids duplicate terminal echo and does not move the
  terminal caret for navigation announcements.
- Use `fish --help` to review bindings at any time.

Run the automated model tests with:

```sh
python3 -m unittest discover -v
```

## NVDA listening check

In Windows Terminal with NVDA running, start a disposable file:

```powershell
fish "$env:TEMP\fish-nvda-check.txt"
```

1. Type `hello world` and press Space. Individual letters should be spoken while
   typing; Space should produce `world space`.
2. Press Left three times. Each press should speak only the current character.
3. Press Down onto a row with text. NVDA should immediately read that visual
   row, with no cursor marker or position status. Press F2 and repeat; it should
   say the logical line number, a comma, then the content.
4. Press Home, then Ctrl+Shift+Right. Fish should speak the selected word followed
   by `selected`. Press Ctrl+C, End, and Ctrl+V to verify copy and paste.
5. Narrow Windows Terminal and enter a long sentence. Up and Down should move
   through soft-wrapped visual rows without adding newline characters.
6. Enter two text blocks separated by a blank line. Ctrl+Up and Ctrl+Down should
   announce the top and bottom block edges. Ctrl+Home and Ctrl+End should announce
   the first and last file positions.
7. Press Ctrl+S and listen for `saved`. Add another character and press Ctrl+Q:
   Fish should warn about unsaved changes and remain open. Ctrl+Q again should
   discard that last edit and close.

If NVDA misses or repeats an announcement, note the key pressed and the exact
last phrase heard. That distinguishes terminal timing from wording or navigation
issues and makes the feedback directly reproducible.

## License

Fish is open source under the [MIT License](LICENSE). You may use, copy, modify,
and distribute it, including in commercial projects.

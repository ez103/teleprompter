# Teleprompter

Read a script from a teleprompter that follows your voice, record yourself, then trim the take, fit it to a time limit and export it.

Double-click `Teleprompter.bat` to start. The first run on a new computer installs what it needs, including a 40 MB English speech model. After that it works offline, and audio and video stay on your computer.

## Using it

1. **Script**: paste text, or open a `.txt`, `.md`, `.docx` or `.pdf`.
2. **Studio**: press Space to record. Read words dim and the script follows you. It waits while you ad-lib and moves with you if you skip ahead or start a sentence again.
3. **Review**: drag the yellow handles or accept the suggested trim. Enter a time limit to have the speed set for you, or choose the speed yourself. Your voice keeps its pitch. If your lips and voice don't line up, move the audio sync slider while the take plays. The setting is remembered for later takes.

To work on an earlier recording, click **Open a take** on the first screen.

| Key | Action |
| --- | --- |
| Space | Record or stop, play or pause |
| Up, Down, mouse wheel | Move the script by a line |
| Click a word | Continue from that word |
| F11 | Full screen, which puts the text closest to the camera |

Every take is kept in `Videos\Teleprompter`, so delete old ones when you need the space.

## Code

| Module | Purpose |
| --- | --- |
| `script.py` | Loads files and maps displayed words to spoken words |
| `tracker.py` | Finds the reader's place in the script |
| `speech.py` | Offline speech recognition (Vosk) |
| `recorder.py` | Camera and microphone capture |
| `media.py`, `exporter.py` | Trim suggestion, speed calculation and ffmpeg export |
| `prompter_view.py`, `widgets.py`, `theme.py` | Custom widgets and styling |
| `*_page.py`, `window.py` | The three screens and the window that connects them |

Tests: `.venv\Scripts\python -m pip install pytest`, then `.venv\Scripts\python -m pytest`.

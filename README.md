# Hark

[![tests](https://github.com/KCMake/hark/actions/workflows/tests.yml/badge.svg)](https://github.com/KCMake/hark/actions/workflows/tests.yml)

**Hold a key, talk, and clean text appears at your cursor, in any Mac app.**

Hark is a local, free voice dictation app inspired by [Wispr Flow](https://wisprflow.ai). Speech recognition runs on your Mac's GPU, so there is no account or subscription, and your voice never leaves the computer.

> You say: *"um, meet me at 6pm, actually no, 7pm"*
> You get: `Meet me at 7pm.` (with the optional AI cleanup)

*Early version. Not affiliated with Wispr.*

## Features

- **Push-to-talk or hands-free** in any text field
- **Cleanup** of filler words, stutters and spacing, plus "scratch that" and "new line"
- **Optional AI cleanup** with a local model, for self-corrections and spoken lists
- **Command mode:** select text and say "make this shorter"
- **Personal dictionary, snippets and per-app tone**, all in one settings file
- **Whisper-friendly:** quiet speech is boosted before transcription

## Install

You need an Apple Silicon Mac with macOS 15 or later, and about 3 GB of free space (6 GB with AI cleanup).

```bash
git clone https://github.com/KCMake/hark.git
cd hark
open "Start Hark.command"
```

The script installs [uv](https://docs.astral.sh/uv/) if it's missing, then the Python packages. On first launch Hark downloads the speech model (about 1.6 GB, once).

1. Allow **Accessibility** for your terminal app when macOS asks. Hark needs it to see the hotkey and paste.
2. Wait for **◉** in the menu bar.
3. Click into a text field, hold **right Option**, talk, let go. Allow the **Microphone** the first time.

If the keys do nothing after you grant access, quit and start Hark again. Keep the terminal window open while you use it.

**AI cleanup (optional):** install [Ollama](https://ollama.com), then run `ollama pull gemma3:4b` (about 3.3 GB). Hark finds it automatically.

## Controls

| Do this | Result |
|---|---|
| Hold right Option | Dictate; text is inserted on release |
| Double-tap right Option | Hands-free; press once to finish |
| Select text, hold right Command | Edit it by voice (needs AI cleanup) |
| Esc | Cancel |
| Say "scratch that" | Drop the previous sentence |
| Say "new line" or "new paragraph" | Line breaks |

## Settings

Choose **Edit settings** in the menu bar, or open `~/.config/hark/config.toml`:

```toml
[keys]
dictate = "right_option"

[dictionary]
words = ["Georgia Tech", "FastAPI"]        # spellings to expect

[dictionary.replace]
"git hub" = "GitHub"                       # what it hears = what you want

[snippets]
"my github" = "https://github.com/KCMake"  # say only the trigger to paste it

[styles]
"com.apple.mail" = "professional email"    # tone hint per app
```

Every option is explained in [`default_config.toml`](hark/default_config.toml).

## How it works

```mermaid
flowchart LR
    K["Key held<br/>controller.py"] --> A["Microphone<br/>audio.py"]
    A --> S["Whisper on the GPU<br/>speech.py"]
    S --> R["Cleanup rules<br/>cleanup.py"]
    R -.->|optional| L["Local LLM +<br/>safety check"]
    R --> P["Paste at cursor<br/>mac.py"]
    L --> P
```

| File | Job | Design choice |
|---|---|---|
| `controller.py` | Hold, double-tap, cancel | A pure state machine with a replaceable clock, so timing can be tested |
| `audio.py` | Recording, silence check, volume | Whisper invents text when given silence, so silent clips are dropped |
| `speech.py` | Speech to text | Dictionary words go into Whisper's prompt to steer spelling |
| `cleanup.py` | Rules, LLM, safety check | Small LLMs sometimes *answer* a dictated question. `faithful()` compares the words and falls back to the rules |
| `pipeline.py` | Connects the stages | Any LLM failure still gives you the rules version |
| `mac.py` | Keys, pasting, on-screen pill | Pasting works almost everywhere, and the clipboard is restored after |
| `app.py` | Menu bar and threads | One worker thread owns Whisper, so the interface stays responsive |

## Privacy

- Audio is kept in memory and never saved. Transcripts aren't saved either.
- Hark listens for its hotkeys system-wide but doesn't record or log other keys.
- Dictation is sent out only if you point `[llm] url` at a hosted service, which then receives the text (never the audio).

## Limits

- It runs from a terminal window; there is no standalone app yet.
- Unusual clipboard formats may not survive the restore after a paste.
- macOS hides key presses in password fields, so dictation may not work there.
- With nothing selected, some editors (such as VS Code) copy the whole line, and Command mode will use it.

## Development

```bash
uv run pytest
```

The tests cover key timing, cleanup rules, silence handling and LLM fallbacks. They don't cover the microphone, real transcription or pasting.

## Credits

Built on OpenAI's [Whisper](https://github.com/openai/whisper), Apple's [MLX](https://github.com/ml-explore/mlx) and `mlx-whisper`, and optionally [Ollama](https://ollama.com).

## License

[MIT](LICENSE)

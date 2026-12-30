# Video take selection tool

You filmed a scripted video. Now you have dozens of camera clips, dozens of mic recordings, five versions of every line, and half of it is false starts and chatter.

With this repo, a coding agent (Claude Code or a similar one) turns that into a list you can work with:

- copies the recordings from camera and phone, without changing anything on them
- matches the mic sound to the camera clips
- transcribes everything on your own computer
- finds all takes and sorts them by section of your script
- opens a local web app where you listen, rank, trash and mark what needs a retake
- gives the edit a file with the exact times of your choices in the original files

![The app with the demo project](docs/screenshot.jpg)

## Use it for your video

1. Clone the repo and open your agent in the folder.
2. Connect camera (or its card) and phone.
3. Tell your agent something like this:

> Read AGENTS.md and do this for my video. My script is in `<file>`. The camera and the phone are connected, only use the recordings from today. Only copy, don't change anything on the devices.

The agent does the rest and asks if something is missing. It works best with an agent that can start subagents, because the sorting is done twice, independently, and then compared.

## Look at the app first

Needs only Python 3.10 or newer and ffmpeg:

```
python3 demo/make_demo.py
python3 start.py --project demo/project
```

## What you need

- Python 3.10+, [ffmpeg](https://ffmpeg.org), and the packages in `requirements.txt`
- about 4 GB of free memory for the speech models, no graphics card
- disk space for a copy of the recordings, plus about 10 %

## Good to know

- **Everything stays on your computer.** The app only answers on 127.0.0.1, transcription is local. The speech models are downloaded once on first use. Your agent reads the transcripts, so these do go to the company behind your agent.
- All recordings and choices are in `project/`, which git ignores.
- Every click in the app is saved at once and copied to a backup folder.
- Trash in the app never deletes a recording.
- One camera and one mic at a time. Several mic recordings one after the other during a clip are fine; two mics running at once would list every take twice.
- We built and used this on Linux, for an English video. This general version was only tested briefly, and not on macOS, Windows or in other languages. Your agent can fix what it runs into.

## What is in here

| | |
|---|---|
| `AGENTS.md` | the whole method, step by step, for your agent |
| `app/`, `start.py` | the web app |
| `pipeline/` | copying, matching, transcribing, cutting, checks |
| `docs/` | file formats, brief for the sorting agents |
| `examples/` | settings and script to start from |
| `demo/` | makes a small made-up project |
| `backup.py` | full backup of your work |

<p align="center"><img src="desktop/build/icon.png" width="88" alt="Ultron logo"></p>

<h1 align="center">Ultron</h1>

<p align="center">A desktop assistant for software developers that keeps simple and private work on your computer and sends only complex work to the cloud.</p>

![Ultron chat](docs/chat.png)

## What it does

- **Hybrid routing.** A local model reads each request and picks where it runs. Every reply shows which model wrote it and why.
- **Coding help.** Debug, write or explain code. Longer debugging requests run in two steps: find the cause, then write the fix.
- **Project agent.** Right-click a folder and choose **Open with Ultron**. It reads the code files one by one, takes notes, lists errors, missing parts and suggestions, and edits the files when you ask. Every change is shown line by line and can be undone.
- **Daily digest.** Reads Hacker News, GitHub Blog, InfoQ, Stack Overflow Blog and DEV Community, then picks the stories worth knowing.
- **Memory.** Remembers your tools, preferences and past tasks. You can see and delete everything it saved.
- **Voice.** Dictate in English and see the words as you speak, or press **Voice** for a hands-free conversation. Ultron reads the meaning of an answer aloud and leaves the code on screen. Speech runs on your computer.
- **Desktop tasks.** Opens apps and websites after you confirm, saves notes and sets reminders. One message can hold several tasks.
- **Voice from anywhere.** Ultron keeps running in the system tray. Press **Alt + Space** to talk to it from any program.
- **Prompt lab.** Sends one message through zero-shot, few-shot and refined prompts so you can compare the results.

The interface is available in English and Turkish. Ultron replies in English.

## Install

You need Windows 10 or 11 and [Ollama](https://ollama.com/download). A graphics card with 8 GB of memory is recommended.

1. Download the local model: `ollama pull qwen3:8b`
2. Download `Ultron-Setup-0.1.0.exe` from the [Releases page](../../releases/latest) and run it.
   The installer is not code signed, so Windows may show "Windows protected your PC". Choose **More info**, then **Run anyway**, or run Ultron from source instead.
3. Optional: [add a Gemini API key](#get-a-gemini-api-key) to turn on the cloud model. Everything else works without it.

The first dictation downloads a speech model of about 140 MB. The first spoken reply downloads an English voice of about 190 MB. Both work offline afterwards.

If the chosen Gemini model is overloaded, Ultron tries `gemini-3.5-flash` and then `gemini-3.1-flash-lite`. Each reply names the model that wrote it.

## Get a Gemini API key

The key is optional. Without it, Ultron uses only the local model and nothing is sent to Google's AI.

1. Open **[aistudio.google.com/apikey](https://aistudio.google.com/apikey)** and sign in with your Google account.
2. Accept the terms if Google asks. New users get a project and a first key automatically.
3. If there is no key in the list, choose **Create API key** and pick a project.
4. Copy the key.
5. In Ultron, open **Settings**, paste it into **Gemini API key** and choose **Save**. The cloud model changes to "ready".

A new key can take about a minute to start working. Google's own guide is [here](https://ai.google.dev/gemini-api/docs/api-key).

- **Cost.** Google has a free tier with limits. Some models need a paid plan. See [pricing](https://ai.google.dev/gemini-api/docs/pricing).
- **Privacy.** On the free tier, Google uses what you send to improve its products. Use **On device** for anything sensitive.
- **Keep the key secret.** Ultron saves it only in `%APPDATA%\Ultron\data\.env` on your computer. Never put it in the code, a screenshot or a Git repository. If it leaks, delete it in AI Studio and create a new one.

When you run from source you can set the `GEMINI_API_KEY` environment variable instead.

## Run from source

You need Python 3.11 or newer and Node.js 22 or newer.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

cd ..\desktop
npm install
npm run dev
```

To build the installer, run `backend\.venv\Scripts\pip install -r backend\requirements-dev.txt` from the project folder, then `npm run build:win` inside `desktop`.

## How it works

```
Electron + React  ──HTTP on 127.0.0.1──>  Python service (FastAPI)
                                             ├─ router ──> Ollama (local) or Gemini (cloud)
                                             ├─ project agent ──> the folder you opened
                                             ├─ memory, notes and reminders (SQLite)
                                             ├─ news reader
                                             └─ dictation (faster-whisper) and voice (Kokoro)
```

| Folder | Contents |
|---|---|
| `backend/ultron` | Prompts, routing, memory, news, desktop tasks and speech |
| `backend/ultron/project` | The project agent: file rules, checks, review and editing |
| `backend/evaluation` | Test sets and scripts that measure the prompts and the project agent |
| `examples/kahve-duragi` | A small cafe website with mistakes added on purpose, for trying the project agent |
| `backend/tests` | Automated tests |
| `desktop/src` | Desktop window and interface |

### Project agent

1. **Review.** Simple code checks find broken links, wrong ids, spelling mistakes, unclosed brackets or tags, and text that is added as if it were a number. The model then reads each file with the notes from the earlier files.
2. **Plan.** Your message becomes a plan: which findings to solve, in which files.
3. **Edit.** The model rewrites one file at a time. A version that breaks a link, leaves a bracket or tag open, changes a price or another number on the page during a fix, or looks incomplete is not saved.
4. **Check.** Ultron reviews the changed scripts again and fixes what is left. Findings that are already solved leave the list, and it says which ones it could not solve.

It edits without asking, but only inside the folder you opened. It does not delete your files, run commands or read hidden and secret files such as `.env`. A backup is kept before every change. The local model is the default, so your code stays on your computer unless you choose **Cloud**.

On Windows 11 the menu entry is under **Show more options**.

![Ultron project page](docs/project.png)

## Prompt design

Every prompt is in [`backend/ultron/prompts.py`](backend/ultron/prompts.py) and follows five steps: task definition, role assignment, formatting, context and refinement.

| Technique | Where it is used |
|---|---|
| Prompt as a program | Fixed rules that every answer follows |
| Prompt as memory | Saved preferences are added to the context |
| Input and output templates | JSON for routing, tasks, memory and the digest; Markdown for answers |
| Few-shot examples | Routing, task extraction and memory |
| Step-by-step reasoning and task chaining | Debugging: analysis first, then the fix. Several tasks in one message: split, then solve each. Projects: review, plan, edit, check |
| Role and audience change | The same answer is rewritten for listening before it is read aloud |

### Results

We ran 50 test messages three times each with `qwen3:8b` at temperature 0.7 on 22 December 2026.

| Task | Prompt | Correct format | All fields correct | Same answer in all three runs |
|---|---|---|---|---|
| Classify a request (30 messages) | Zero-shot | 8% | 59% | 97% |
| | Few-shot | 99% | 72% | 90% |
| | Refined | 100% | 100% | 100% |
| Extract an action (20 messages) | Zero-shot | 95% | 85% | 95% |
| | Few-shot | 100% | 100% | 100% |
| | Refined | 100% | 100% | 100% |

Correct format means plain JSON with the right value types. Examples fixed the format. The refined prompt also defines each label, which fixed the remaining classification errors. For action extraction, few-shot was already enough.

The test set is small and was written together with the prompts, so expect lower scores on new messages. The model's answers are in [`backend/evaluation/results`](backend/evaluation/results).

We also measured the project agent on three small websites with mistakes that we added on purpose. Each was reviewed and fixed once with `qwen3:8b` at temperature 0 on 23 December 2026.

| Website | Known mistakes | Found in the first review | Fixed after "solve every finding" | False alarms |
|---|---|---|---|---|
| `kahve-duragi` | 13 | 11 | 12 | 0 |
| `reading-list` | 10 | 8 | 8 | 0 |
| `club-page` | 11 | 8 | 10 | 0 |

We used the first two websites while writing the prompts and checks. `club-page` was written afterwards and nothing was changed for it. Results can differ between runs: while we were testing, one run on `kahve-duragi` fixed 11 of 13, and one earlier version saved a script that was cut off. Such files are refused now. Some mistakes are found by code checks and some by the model. A mistake can be fixed without being listed, because the model rewrites the whole file. Fixes were checked with text patterns and a check for broken files, not by running the websites. A review took 36 to 48 seconds and fixing took 53 to 92 seconds.

To run the measurements yourself:

```powershell
cd backend
.venv\Scripts\python evaluation\run.py
.venv\Scripts\python evaluation\project.py
```

## Privacy

- In Auto mode, requests detected as private stay on your computer, even if the local model fails.
- Private messages and memories are left out of later cloud requests.
- Detection can miss things. Choose **On device** when it matters. Choosing **Cloud** always sends that message to Gemini.
- Chats, memories and the API key are stored unencrypted in `%APPDATA%\Ultron\data`.

## Limits

- Models make mistakes. Check code before you use it.
- Digest summaries are based on headlines and short excerpts, not full articles.
- Ultron can open only a fixed list of apps. It cannot delete your files or run commands.
- The project agent is made for small projects: up to 60 files of 60 KB. It misses some mistakes, so check the changes. Contact details in files that it creates are made up.

## Authors

Osman Demir and Mohammad Poorghadimi Anbardan. Built for SE421 Prompt Engineering at Üsküdar University.

Released under the [MIT License](LICENSE). The Windows installer also contains phonemizer and eSpeak NG, which are licensed under GPL-3.0.

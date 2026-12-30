# Bebop

Bebop is a desktop assistant for Windows with a big mouth. You type or say "Hey Bebop", and he opens programs, controls your music and YouTube, sets timers, finds your files, looks at your screen, clicks things for you, and plays some games by himself.

![Bebop's window](docs/screenshot.png)

## What you need

- Windows 10 or 11, 64-bit
- Python 3.11, 64-bit (step 1)
- About 3 GB of free space, more if you add a local model
- **One brain for Bebop**, either of these:
  - a Claude or Gemini key. Works on any PC. Gemini has a free plan.
  - a model on your own PC. Free and private, but it needs a good graphics card.
- A microphone if you want to talk to him. Typing works without one.

## Setup

### 1. Install Python 3.11

Press the Windows key, type `cmd`, press Enter, and paste this:

```
winget install -e --id Python.Python.3.11
```

Other versions can be installed too. Bebop picks 3.11 by himself.

### 2. Get Bebop

On this page click **Code**, then **Download ZIP**. Right-click the zip, choose **Extract All**, and put the folder somewhere you can write, such as `C:\Bebop`. Don't use `Program Files`.

### 3. Start him

Double-click `start Bebop.bat`. If Windows warns you about a downloaded file, click **More info**, then **Run anyway**.

The first start downloads his parts, which can take some minutes. Then he asks for your name, your pronouns and your headset. After that his window opens. Later starts are quick.

### 4. Give him a brain

Simple commands such as "open YouTube", "set a timer for 5 minutes" or "volume up" already work. For everything else, do A, B or both.

**A. An online model.** Find the **Models** panel on the left and click **Add key** next to a model.

| Model | Where to get the key | Price |
| --- | --- | --- |
| Claude Haiku 5.5 | [Claude keys](https://platform.claude.com/settings/keys), after adding [credit](https://platform.claude.com/settings/billing) | Paid. Bebop stops at 20 ₪ a month (about $6) |
| Gemini Helium, Gemini 4 Hydrogen and Gemini 3.8 Flash | [Google AI Studio](https://aistudio.google.com/apikey). One key opens all three | Free plan with a daily limit. If billing is on in your Google project, Google charges you and Bebop's monthly limit doesn't count it |
| Gemma 4 26B, only for reading files | [Cloudflare Workers AI](https://dash.cloudflare.com/?to=/:account/ai/workers-ai), **Use REST API** | Free plan |

One key is enough. A Claude subscription is not the same as API credit. You can change the monthly limit in `app\my settings.txt`.

With a Google key, hard questions go to Gemini Helium first, also when you chose Claude. Click **Edit** in the Models panel to change that, or to choose which models it shows, their names, order and daily limits.

> A key is like a password. Paste it only into Bebop, never into a chat or a GitHub issue.

**B. A model on your PC.**

1. Install [LM Studio](https://lmstudio.ai).
2. In LM Studio, search for **Qwen3.5** and download a version that can see pictures. The 4B used about 3 GB of graphics memory when we measured it, the 9B about 10 GB. The 9B is clearly better.
3. Open the **Developer** tab and turn on **Start server**.
4. In Bebop's **Models** panel, click **Local model**.

Without LM Studio, Bebop says at every start that he couldn't open it. If you only use a key, ignore that.

### 5. Talk to him

Say "Hey Bebop" and then what you want. The first time, he downloads a speech model (about 500 MB), so give him a few minutes. He understands English.

## Try these

- "Open YouTube and find a video about black holes"
- "Remind me to call Mom at 7"
- "What's on my screen?"
- "Find my history essay"
- "Put Discord on the left half"
- "Tell me about Batman" (a card with facts and pictures from Wikipedia or the web)
- "How to tame a wolf in Minecraft" (an answer from the web, with a card)
- "How fast is it?" or "tell me more" after a card (he adds a short summary with its source)
- "Deep search the best mouse for small hands" (he searches the web without opening anything)
- Send him a link and ask what it says
- "What time is it in Sweden?"
- "Overdrive" (a different look, say it again to end it)
- "Switch the model to Gemini"
- "Stop"

**Ctrl+Alt+X stops him at any time.**

The **Shortcuts** panel has your own buttons. **New** makes one that opens or closes programs, opens websites or tells Bebop something, and **Edit** changes them.

The **Abilities** page has reminders, weather, news, routines, Gmail (he only reads and saves drafts), Google Calendar and PC care.

He plays Bloons TD 6, Game Dev Tycoon, Plague Inc, and chess against the bots on chess.com. He tries other games by looking at the screen, with mixed results. Some games need a mod, and he tells you when.

## Before you let him loose

- He really moves your mouse and types. He asks before he deletes, sends, buys, installs or shuts down, but he can still make mistakes. Watch him at first.
- He swears and roasts you. Change that in `app\bebop persona.txt` and `app\game persona.txt`.
- He was built for one person's PC. On yours some things may not work.

## What leaves your PC

| What | Where it goes |
| --- | --- |
| Your requests, and pictures of your screen when he looks at it | Claude or Gemini, if you chose one. Hard questions go to Google first if you added its key, also when you chose Claude. With a local model chosen, nowhere |
| What he says out loud | Microsoft's online voice |
| The text of a file you ask about | Cloudflare, if you added the Gemma key. Claude, only after you say yes. Otherwise it stays on your PC |
| Searches, "open X" when nothing on your PC is called X, songs, weather, news and the time in other places | The site that answers, such as Google, YouTube, Apple, Open-Meteo, Google News or Wikipedia |
| The topic of "tell me about X" when Wikipedia has no page for it | Wikidata, and Keenable |
| Questions like "how to do X in Y", "what is X", prices, "search it off screen", the Urban Dictionary, and more questions about a card. Not the ones about your files | Keenable, a free web search. Keenable may use searched words for training, so don't ask about private people |
| A link you ask him to read | That page, asked for from your PC without your sign-ins. If it can't be read, Keenable gets the topic from its address |
| A look for a new version, at every start | GitHub. Nothing about you is sent. Turn it off with `updates = off` |
| Your microphone, webcam and clipboard | Nowhere. They stay on your PC |

On Google's free plan, Google may use what you send to improve its products.

Keys and passwords are saved locked to your Windows account. Your chats and logs are saved as plain text in the `app` folder. **Don't share a copy of the folder after you've used it.** Share the GitHub page instead.

## Bebop as a Windows app

After his first start he is in the Start menu and under Settings > Apps > Installed apps. **Uninstall** there only takes those entries away. To remove him completely, also delete his folder.

## Updates

Each time you open `start Bebop.bat`, he looks on this page for a new version. If there is one, he shows what's new and asks: **Y** installs it, **N** asks again next time, **S** skips that version.

- Your settings, keys, chats, layout and shortcuts stay.
- If you changed his character texts, a game guide or a sound, he keeps yours and puts the new one beside it.
- If an update fails, he puts the old version back.
- Changes you made in the `.py` files are replaced.

If your copy has no `update.py`, download the zip once more to get this.

## Settings

Open `app\my settings.txt`, change it, save, and restart Bebop.

| Setting | Meaning |
| --- | --- |
| `name`, `pronouns` | What he calls you |
| `headset` | Part of your headset's name. He then uses it, and you can talk over him |
| `server` | Where the local model answers. LM Studio uses port 1234 |
| `country` | Two letters, for looking up songs |
| `monthly` | How many shekels a month Claude may cost |
| `updates` | `ask` or `off` |

## Extras, only if you want them

- **Hand control:** open `app\hand test\start hand test.bat` once. It needs a webcam.
- **Eye tracking (experiment):** open `app\eye tracking\start eye tracking.bat`. It works on its own and needs a webcam.
- **CPU temperature:** open `app\cpu temperature\install.bat`. It asks for administrator rights, because it installs a sensor driver. `remove.bat` takes it away, except the driver.
- **Faster speech recognition:** if you already run [whisper.cpp](https://github.com/ggml-org/whisper.cpp)'s `whisper-server` on port 8080, Bebop uses it. He also starts it himself if there is a `whisper.bat` beside `start Bebop.bat`.
- **Your own sounds:** put other .wav files with the same names in `app\sounds`. For the alarm, put `my alarm.mp3` in the `app` folder.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "Bebop needs Python 3.11" | Do step 1, then open `start Bebop.bat` again |
| "Something went wrong" in the black window | Check your internet and open the file again. If it stays, delete `app\env` and try once more |
| He opens but can't hear or talk | Close him and open `start Bebop.bat` again. Then look in `app\ears error.txt` |
| He hears you badly | Set the right microphone as the default in Windows, or fill in `headset` |
| "its server is off" | Turn on **Start server** in LM Studio |
| The local model isn't found | Check that `server` in `app\my settings.txt` has LM Studio's port |
| He is very slow with the local model | Set GPU offload to the maximum in LM Studio, or use a smaller model |
| "has no credit left" | Add credit on the Claude billing page, or use Gemini |
| Nothing happens at all | Look in `app\check.txt`. It lists what works on your PC |

If you ask for help, read a log before you post it. `last chats.txt` and `last tasks.txt` have your own words in them.

## Remove him

Close Bebop, run `app\cpu temperature\remove.bat` if you installed that, and delete the folder. The speech model stays in `C:\Users\<you>\.cache\huggingface`.

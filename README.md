# Giveaway Bot

Advanced Discord giveaway bot (discord.py 2.x, SQLite). Every command works as a prefix command **and** a slash command.

## Setup
1. `pip install -r requirements.txt`
2. Copy `.env.example` → `.env`, add your token.
3. In the Developer Portal enable **Server Members** and **Message Content** intents.
4. Invite with scopes `bot` + `applications.commands`; permissions: View Channel, Send Messages, Embed Links, Read Message History.
5. `python main.py`, then run `!gsync` (owner only) once to register slash commands.

## Custom emojis
Edit `emoji.py` – paste `<:name:id>` / `<a:name:id>` strings.

## Commands
| Command | What it does |
|---|---|
| `gstart <duration> <winners> --prize …` | Start a giveaway. Options: `--role`, `--bonus "@Role=3, VIP=2"`, `--age <days>`, `--joined <days>`, `--channel`, `--note`, `--image <url>`. You can also **attach an image or GIF** to the command (or use the `file` option on the slash command) |
| `gend [id]` | End now |
| `greroll [id] [amount]` | Reroll winners |
| `gmanage [id]` | Interactive panel (end, reroll, edit, change time, entries, cancel) |
| `glist` | Active giveaways |
| `gmanager role set/reset` | Role allowed to manage giveaways |
| `gping role set/reset` | Role pinged on new giveaways |
| `giveaway config` | Toggle DM winners / ping on start, embed colour |
| `gban user add/remove/show` | Ban users from giveaways |
| `reset gban` | Clear all giveaway bans |

`[id]` = giveaway number (`#12`), message ID, or message link. Omit it to use the latest giveaway in the channel.

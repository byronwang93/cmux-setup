# cmux-setup

A clean, Rex-style sidebar for [cmux](https://cmux.com): every tab lives in a collapsible group, with icons and a "working" indicator for Claude. Also sets the terminal font to SF Mono.

<img src="docs/sidebar.png" width="238" alt="Sidebar with groups and tab icons">

## Install

```sh
git clone https://github.com/byronwang93/cmux-setup && cd cmux-setup && ./install.sh
```

Needs cmux 0.65 or newer, run from `/Applications`; the installer warns if either isn't the case. It backs up anything it changes. To update later, run `git pull && ./install.sh`.

## What it does

**Groups.** Click **＋ New group**, type a name and press Return. Hover a group label for **⊕** (new tab in the group) and the chevron (collapse). The group holding the tab you're on always shows its ⊕, and right-clicking any group label offers **New Chat**.

**Drag and drop.** Drag tabs from one group to another, or drag a group's label to move the whole group.

<img src="docs/groups.png" width="238" alt="Collapsed groups and naming a new group">

**Every tab is in a group.** New tabs join the group you're in. Anything left loose goes to **Inbox**.

**Order stays put.** Tabs and groups don't jump to the top when a chat gets activity; they only move when you drag them.

**Icons.** Right-click a tab → **Icon** / **Icon Colour**. *Auto* shows the Claude tile while Claude is running, and a terminal otherwise.

<img src="docs/icons.png" width="455" alt="Icon menu">

**Working dots.** Three dots appear on a tab while Claude is mid-turn in it. If cmux misses the end of a turn, the dots stop after 5 minutes with no activity.

**Finished badge.** When Claude finishes in a tab you're not on, the tab shows a **1** until you open it. This works even when cmux holds its own badge back because Claude left something running in the background.

**Closing tabs.** The tab you're on always shows an X; other tabs show it on hover. The X closes a tab for good, even with something still running, so it doesn't come back when cmux reopens. If Claude is mid-turn, the first click turns the X into a red **Close** and the second click closes.

**Voice mode.** Hear and answer Claude from across the room with AirPods. Click **Voice mode** at the bottom of the sidebar, then start with "hey Pikachu":

| Say | It |
|---|---|
| "Read roblox" | reads a short version of Claude's latest reply in that tab ("more" for the rest) |
| "Tell roblox to add a menu" | repeats your prompt back and sends it when you say "send" (or "change it", "cancel") |
| "Go to roblox" | switches tabs; after that, "read this" and "reply…" mean that tab |
| "Compact this" | compacts the chat |
| "New tab in Projects called recipes" | opens a tab with Claude running |
| "List my tabs", "What needs me?" | says what's open, or what's finished |
| "Repeat that", "Stop", "Skip", "Help" | |
| "Stop listening" | turns voice mode off |

Or ask in your own words: "hey Pikachu, give me an overview of what roblox did", "what's left to do here?". Anything that isn't one of the phrases above goes to your own `claude` with the recent chat from your tabs, so it uses a little of your Claude plan (set `"model": ""` to turn that off).

A ding means it caught "hey Pikachu", and a lower sound means it has stopped listening and is working on it. You can say it all in one go or wait for the ding.

Replies are kept short: long ones are cut down to a sentence or two (by the same `claude`), and prompts you send by voice ask for a "TL;DR" line at the end, which is what gets read. Say "more" for the full reply.

There's nothing to say at the end; just stop talking. It waits about 1 second after a command and 2 after a prompt.

It also speaks up when Claude finishes in a tab, or needs permission (only the word "approve" approves). For 10 seconds after it speaks, you don't need "hey Pikachu". It turns itself off after an hour without a command.

Speech is recognised and spoken on your Mac, and no audio leaves it. The microphone is on for as long as voice mode is, and the Mac is kept awake. Needs macOS 26 and Apple's command line tools. The first time, macOS asks to let cmux use the microphone, which covers anything you run in cmux. Right-click the row for a log; the last run's is also kept in `~/Library/Logs/cmux-voice.log`.

Optional settings go in `~/.config/cmux/voice.json`:

```json
{ "groups": ["Personal Projects"], "new_tab_folder": "~/Desktop", "wake_word": "Pikachu", "model": "sonnet", "off_after_minutes": 60 }
```

`wake_word` can be any real word; made-up ones, and "cmux", are often misheard. `groups` limits which tabs it reads out and sends prompts to; leave it out for all of them.

## Files

| File | Installs to |
|---|---|
| `sidebars/clean.js` | `~/.config/cmux/sidebars/clean.js` |
| `voice/voice.py`, `voice/ear.swift` | `~/.config/cmux/voice/` (the helper is built on your Mac) |
| (setting) | `"reorderOnNotification": false` in `~/.config/cmux/cmux.json` |
| `ghostty/config` | added as a block at the end of `~/.config/ghostty/config`, keeping your existing settings |

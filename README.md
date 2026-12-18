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

## Files

| File | Installs to |
|---|---|
| `sidebars/clean.js` | `~/.config/cmux/sidebars/clean.js` |
| (setting) | `"reorderOnNotification": false` in `~/.config/cmux/cmux.json` |
| `ghostty/config` | added as a block at the end of `~/.config/ghostty/config`, keeping your existing settings |

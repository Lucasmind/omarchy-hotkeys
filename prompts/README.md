# The prompts that built it

These are the prompts Rob used to build the hotkeys helper with Claude Code on 26 December 2026, in order.
Each one is copied word for word from the session log, typos included. Some were typed, some dictated.
Some are answers to questions Claude asked; those are marked, with the question in short.

Left out: status pings ("Qwen seems to be done its current task"), questions about unrelated things (the cost of other models, a skill for the local model), and the commands `/context` and `exit`. Everything before the kick-off was about other work.

Claude's replies are not included. The specs it wrote for the local model are in the repo root (`SPEC-*.md`), and its design notes are in `DESIGN.md`.

## 1. The kick-off

```text
Make a note to try the 12 tasks test to setting whats going on with task slowdown. Then lets get into building our local tool to help with the hokeys in omarchy.
```

**What it led to:** The first sentence is about an earlier local-model benchmark; the second started this project. Claude answered with three questions.

## 2. What the tool should do

*Answer to Claude's question:*

```text
One cheat sheet for all apps, Learn what I use, Ask in plain English, " I want this to be a little tool thats installed natively in omarchy. It sits in the top corner tray as a helper. If I click on it, it opnes a small text search below the top bar that allows me to ask a question about a hotkey in natural language and it returns the hot key combination right under the search. Alternatively, if I hold down the super key, we should get a transparent overlay on the screen that shows context aware hotkeys. Combinations for omarchy, and apps that are avialble in that current virtual desktop. For example if herdr and chrome are open we should get hotkey guidance for them and for omarchy itself. If there is the possiblity of collision of hotkeys we should get notified of that in red somehow. on the cheat sheet if I hold super and shift it should filter to show only the relevant options after that and they should become larger on screen because I can't see very well I am getting old. The natural language search should be extremely fast, try to come up with a way to make that fast. I am thinking System 1 fast, like JEV would give us. But don't use JEV use local models only. "
```

**What it led to:** Answer to Claude's question "What should our hotkey tool do that Omarchy's own keybinding menus don't?" (he ticked three options, then wrote the rest). This became the spec: a tray helper, plain-English search, a Super-hold overlay, clashes in red, Super+Shift filtered and larger, fast search with local models only.

## 3. What form it should take

*Answer to Claude's question:*

```text
I am actually not sure how to answer this, I described what I wanted before in the previous prompt use that to figure out what makes the most sense. 
```

**What it led to:** Answer to "What form should the tool take?" Claude chose an Omarchy shell plugin: a bar widget, a search panel and a full-screen overlay.

## 4. Who builds it

*Answer to Claude's question:*

```text
Yes local subagent builds it, claude you do the design and orchestration. If the local model is getting stuck, you can complete the task. The goal here, is to offload work locally, not to our detriment. We want to split the work, not force the local model to do everything while you just watch. 
```

**What it led to:** Answer to "Should the local model build this?" This set the split: Claude designs, writes specs, reviews and takes over when stuck; the local Qwen model writes the well-bounded parts.

## 5. No second model

*Answer to Claude's question:*

```text
No no, we use Qwen 4 for this work too. Just rig it up to be highly responsive, I don't want to run another model. 
```

**What it led to:** Claude had proposed a small separate embedding model for search. This answer led to Qwen answering searches itself, kept fast with a cached prompt prefix and a tiny answer (line numbers only).

## 6. Hold delay

*Answer to Claude's question:*

```text
0.7 s
```

**What it led to:** Answer to "How long must Super be held before the cheat sheet appears?" Set to 0.7 s here; changed to 1 s at the end.

## 7. Search as you type

```text
Ideally what I would like, is while I am tryping in the question, qwen starts anticipating what I am going to ask and starts giving me a short list of potentnial hotkeys rather. If its a hit on what I wanted, I can stop typing, if not then as I continue typing it narrows down the list.
```

**What it led to:** Led to sending the unfinished question after a short pause. Qwen guesses up to five keys and the list narrows with each new character.

## 8. Work on your own

```text
Claude, can you independenty work on all these phases with Qwen locally. I am going to go get some breakfast and I will be back to check after? I will answer the question you just asked before I go. If you have any other questions you anticipate, ask them now. Or make a decision and we can change it later.
```

**What it led to:** Claude ran the phases with Qwen while he was away, deciding small questions itself and writing them in DESIGN.md's decision log.

## 9. Physical key test

*Answer to Claude's question:*

```text
Done, Super shortcuts still work
```

**What it led to:** Answer to a test Claude asked for (hold Super, hold Super+Shift, use a normal Super shortcut). It showed a non-consuming Super hold bind leaves every other Super shortcut working.

## 10. Model server at login

*Answer to Claude's question:*

```text
Start Extensa at login (Recommended)
```

**What it led to:** Answer to "Should the model server start at login?" Search can always reach the model, at the cost of the memory it holds.

## 11. Count the tokens

```text
While we are doing this, can you make sure to log all the tokens you use maybe install ccusage if needed. Also we need token totals for everything our local qwen agent does as well. I want to compare at the end.
```

**What it led to:** Led to a token log comparing Claude (paid) with Qwen (local). The script read that machine's own session logs, so it is not in this repo.

## 12. Use the whole screen

```text
Why are all the hotkeys seemingly stuck to the middle of the overlay? There's an entire screen to work with.
```

**What it led to:** The overlay was redone to spread across the full screen in columns, one modifier layer at a time.

## 13. Keep the hand-written lists fresh; phase 4

```text
You said you wrote the chrome and claude code lists by hand. We should make sure those are updated on occasion. Please update the localmodel skill as you stated. So you are saying your total new tokens were approximately 500k and qwens were 2.7M? I need a more detailed breakdown on those token counts. Let's get going on phase 4.
```

**What it led to:** Led to the weekly freshness check for the Chrome and Claude Code lists (tools/check_curated.py and a systemd timer), a detailed token breakdown, and the start of phase 4 (learning which keys get used).

## 14. Give Qwen more

```text
I want to pump the qwen numbers up, but don't degrade quality. What else can you hand off to Qwen while we are building this project?
```

**What it led to:** Claude handed Qwen more of the remaining work: the freshness check, the JavaScript tests and the README spec.

## 15. "Are you sure about the rest?"

```text
I see you had some errors in the claude code keybindings and in the chrome keybings. Are you sure about the rest? Should you check those as well? Also I tried the natural language lookup, for screensaver and I couldn't find anything. I also tried the lookup for screen settings and it seems it gave me an option for changing the background? Maybe I just don't know what I am doing. Hah.
```

**What it led to:** The "it trusted its memory" check. Claude had written the Chrome and Claude Code lists from memory; it re-checked them against the official pages and removed wrong keys. The screensaver search also showed that search did not know Omarchy's menu.

## 16. Fall back to the menu

```text
Yes, if there is no hotkey for what we are looking for. Then we should be directed to the menu option. If there is no hotkey I should be able to select the option from the natural language search by using arrows to get to it, and hit enter.
```

**What it led to:** Search learned the Omarchy menu: menu items became searchable (shown as Super+Space › path) and Enter opens them.

## 17. Double-tap Super

```text
I would like to be able to hotkey the natural language search to open and put the cursor active in it. So I can rapidly look something up. I think I would like the hotkey to be a double tap of super in quick successtion. can we do that?
```

**What it led to:** Led to double-tap Super opening the search with the cursor already in the box.

## 18. Debugging the double tap

```text
Are you sure its live, because I just tried it. It's not live.
```

*Answer to Claude's question:*

```text
Done, it didn't open
```

*Answer to Claude's question:*

```text
Runtime error in lua. 
```

*Answer to Claude's question:*

```text
Error popup again
```

*Added note:* `No`

*Answer to Claude's question:*

```text
It opened
```

**What it led to:** His report and his answers to Claude's test questions. Hyprland's key hook never sees Super on its own, so tap detection moved into the Super hold bind. Lua errors are now caught and written to a log instead of a popup.

## 19. A bug report

```text
Claude, I used double tap to open the search, it worked, then I searched screensaver, and I selected system menu from the list of options below and hit enter. It didn't open the menu. Then when I tried double tap again after, it didn't work.
```

**What it led to:** The commit log shows key-hook state lost in the double-tap rewrite, restored in the next commit.

## 20. Restarts are fine

```text
Seems to be working now, but you restarted
```

```text
Oh no you cna keep restarting we are actively building. I don't care if it failed while you are working on it. I thought I might be reporting a bug.
```

**What it led to:** He was happy for services to restart while the build was going on.

## 21. Finish it

```text
Okay finish it up. I will be back!
```

```text
Well, get qwen to. :)
```

**What it led to:** Claude handed the remaining polish to Qwen.

## 22. Chrome crashing

```text
Why is chrome crashing constantly?
```

**What it led to:** The freshness check ran `chrome --version`, which crashed Chrome on that machine. It now reads Chrome's version from pacman.

## 23. Enter on a shortcut

```text
I tried to hit enter to kick off the quake console from the hotkeys when I searched quake after a super double tap. Do we not use enter to kick off hotkey combinations as well?
```

**What it led to:** Enter now runs Omarchy shortcuts too, through a small recorder (hotkeys-bindrecord.lua) that remembers what each bind does.

## 24. Gaps

```text
Are there any other gaps I should be aware of?
```

**What it led to:** Claude listed the remaining gaps. Several are still open; see "Rough edges" in the main README.

## 25. Common apps

```text
When I press and hold the super key on a page that has no open apps, I don't see common apps in the hotkey cheatsheet. Add those too. and update them with our most commonly used ones as we go.
```

**What it led to:** First try: on an empty workspace the overlay showed the full key lists of common apps.

## 26. Correction

```text
That wasn't what I wanted. I just wanted you to show how to launch the common apps not give me the entire set of irrelevant hotkeys until the app is launched now its cluttered. Also I was noticing if I press and hold super, then I press shift and hold it, nothing changes.
```

**What it led to:** Fixed to what he meant: an empty workspace shows only how to launch the common apps, ranked by use. Shift detection moved into the key hook.

## 27. Double tap broke again

```text
Claude, double tap is broken now. What happened?
```

```text
It did.
```

```text
I was just long pressing before. Is that maybe related.
```

*Answer to Claude's question:*

```text
Didn't open
```

*Answer to Claude's question:*

```text
double tap opened, I did it twice, I held super, the hint screen openeted. Shift did nothing. 
```

*Answer to Claude's question:*

```text
All three worked
```

**What it led to:** His report and test answers ("It did." answers Claude's warning that the search panel might flash open). The logs showed Hyprland gives xkb keycodes (evdev + 8); fixing that fixed the double tap, Shift and usage counting.

## 28. Longer hold

```text
Can you make the long press delay a bit longer, I am slow on the hotkeys. I think 1s should suffice.
```

**What it led to:** The Overlay's hold delay was changed from 0.7 s to 1 s. See "Rough edges" in the main README: the bar widget still passes 0.7 s.

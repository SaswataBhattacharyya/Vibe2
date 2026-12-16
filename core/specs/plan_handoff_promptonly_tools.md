# Plan: ChatGPT handoff, prompt-only mode, Tools page (draft for discussion, 2026-12-16)

Status: **plan only, nothing built.** Three items the owner asked for, plus one open question about the folder picker.

```text
             ┌─────────────── Tools page (C) ───────────────┐
             │ for each job: which tool does it?            │
             │ MCP server · local app · paid API · manual   │
             └──────┬──────────────────────┬────────────────┘
                    │ tool available       │ no tool
                    ▼                      ▼
   agent calls the tool itself      Prompt-only mode (B)
   (Vibe2 never calls tools)        prompts for every step, even before images
                    │                      │
                    │                      ▼
                    │              Handoff (A): Generation batch → ChatGPT or any site
                    │                      │  (you generate, download)
                    ▼                      ▼
             results filed for review  ←  Inbox: drop the files, Vibe2 matches them to slots
                    │
                    ▼
             you approve (always)
```

---

## A. ChatGPT handoff: can it be automated?

**Short answer: half of it, safely.** Vibe2 can prepare everything and file everything back automatically. The middle part, generating inside your ChatGPT chat, is best done by you, or automated through OpenAI's paid image API instead of the chat.

| Way | What you do | What Vibe2 or an agent does | Verdict |
| --- | --- | --- | --- |
| **1. Manual** (built: Copy for another tool) | Copy one pack, paste it in ChatGPT, attach its files, download the result, drop it on the slot. Repeat per item. | Builds each pack and files each result for review. | Works today. Slow for 30 items. |
| **2. Batch + Inbox** (recommended) | Paste each prompt from a batch page, download each result into one folder, then drop the whole folder on the Inbox once. | Builds the batch. Matches every downloaded file to its slot and shows the match for you to confirm. Files them all for review. | Most of the clicking disappears. No account risk. |
| **3. Agent drives your ChatGPT tab** | Watch. | An agent (Claude in Chrome on your signed-in browser) opens a new chat, pastes the prompt, uploads the references, waits, downloads, files. | **Not recommended.** See below. |
| **4. Same prompts through the paid API** | Approve the cost once per batch. | An agent sends the same packs to OpenAI's image API (`gpt-image`, already in `config/local.json` as `openai-image`) and files the results. | The automated route that is allowed. Costs per image. |

**Why not way 3:**
- **Terms of use.** OpenAI's consumer terms list "automatically or programmatically extract data or Output" among the things you may not do. An agent scripting the chat window and downloading images is that. [Likely: the clause is in the current terms; whether a given use breaks it is OpenAI's call.] The risk is to your ChatGPT account.
- **Fragile.** The chat page changes often. Uploads, waiting for generation and finding the download button all break silently.
- **Limits.** Image generation in the app has per-plan limits; a batch run hits them mid-film.
- **Way 4 does the same job legitimately.** If you want it hands-off, the API is the right automated path.

### Way 2 in detail: Generation batch and Inbox

**Generation batch page** (one per kind: character sheets, first frames, storyboard panels, clips):
- A numbered list, in film order: `#07 · C04 first frame`. Each row has Copy for another tool and the files to bring, exactly as built.
- **Mark done** per row, so you know where you are after a break.
- **Download all references (.zip)** for the whole batch, so the files are ready in one folder.

**Inbox** (one drop zone on the Sequence page and on the Clips page):
1. Drop many files at once: a folder, a multi-select, or a zip.
2. Vibe2 proposes where each file goes, in this order:
   - by name, if you renamed it (`C04`, `P012`, `CHR_mouse` anywhere in the name);
   - by batch order, if the files are in download order (ChatGPT names downloads randomly, so order is the usual case);
   - optionally by look: an agent compares each image with the prompts and proposes the match (it only proposes).
3. You see a grid of thumbnails, each with its proposed slot, and change any of them by dragging.
4. **File all for review.** Images go to their slots (earlier images kept in History), clips become new takes in `review/`. Nothing is approved.

**Rules:** the Inbox never overwrites (everything replaced goes to History or the Bin), refuses non-media files exactly like a slot fill does, and records `origin: external` plus the tool name if you type one.

---

## B. Prompt-only mode: prompts for every step, even with no tools and no images

**Goal.** Someone with only an agent (or only ChatGPT) gets every prompt for the whole film: character, prop and set sheets, storyboard panels, first frames, clip prompts and Blender guidance. Images can come later, from anywhere.

### What blocks it today (checked in the code)

| Block | Where | Effect |
| --- | --- | --- |
| A prompt's trace may cite a character, prop or set **only after its sheet image is selected** in step 06 | `trace.check_reference` | Clip and first-frame prompts that name `CHR_mouse` cannot be traced until the mouse image exists |
| H3 references must point to **existing files** | `refs_direct.json` schema (`file` is required) | Clip packs cannot list `<Picture 2> = mouse` before the picture exists |
| Steps 11 and 12 need every earlier step approved or skipped | `approve.require_earlier_steps` | Fine as it is: a cut needs real clips |

Steps 01 to 05 do not depend on images, so they already work prompt-only.

### Changes

1. **Cite the description, not the picture.** A trace may cite a sheet's approved text in the bible (`bible:CHR_mouse`) when its image is not chosen yet. The prompt is marked **written before images**.
2. **Planned references.** `refs_direct.json` may list a reference with `file: null, planned: "CHR_mouse"`. The label (`<Picture 2>`) and its role stay fixed, so the prompt text never changes when the file arrives.
3. **Generation stays gated.** A take request (H3, Blender, any tool) is refused while any of its references is still planned. Prompts can run ahead, but generation cannot.
4. **Re-check when the image arrives.** When a cited sheet or first frame gets approved, every prompt written before images that cites it turns **Check against image** (blue, not amber: nothing is wrong yet).
   - **Re-check** asks the agent to compare the prompt with the approved image (costume, colours, pose, what is in frame) and propose edits as a diff.
   - You accept the diff, edit it, or **Keep as is**. All three clear the mark. Accepting creates a new revision, as any prompt edit does.
   - **Re-check all** on the Prompts page does every marked prompt in one pass.
5. **Blender without Blender.** Prompt-only productions route Blender-guided clips as "layout planned": the camera, blocking and timing notes are written as text guidance. The first-frame prompt is written from the shot board. Step 08 shows **Manual**, not **Missing**.
6. **Prompt book.** One export of the whole film's prompts in film order, with the reference list for each, for people who generate everything elsewhere. It uses the same pack format as Copy for another tool.

### Questions for you

- Should prompts written before images be **approvable** (my recommendation: yes, with the mark visible), or only drafts until the images exist?
- Should Re-check run on its own when an image is approved (uses agent time), or only when you press it (my recommendation)?

### Tests

- A whole production from brief to step 07 with no tools configured: every prompt exists and is traced, no take request is possible.
- Approve the mouse image later: exactly the prompts citing `CHR_mouse` turn Check against image; Keep as is clears them; an accepted diff creates a new revision.
- A planned reference blocks generation, and the same request goes through once the file is approved.
- The Prompt book matches the individual packs, character for character.

---

## C. Tools page: use the tools, MCP servers and paid APIs you already have

**Principle stays:** Vibe2 never calls a tool. Agents call tools; Vibe2 records which tool should do each job, checks that it is reachable, and files the results.

### What the page shows

One row per **job** (not per program), because one program can do several jobs and one job can have several tools:

| Job | Possible tools | Status |
| --- | --- | --- |
| Images (sheets, panels, first frames) | ComfyUI workflow · Vibe Director (MCP `vibe_image`) · OpenAI image API · Manual | each: Ready / Not set up / Not reachable / Manual |
| Clips (H3 direct) | ComfyUI + H3 workflow · Vibe Director tools · Manual | |
| Blender layout | Blender MCP · Blender program · Manual (text guidance) | |
| Edit and timeline | Vibe2 itself (FFmpeg) · Kdenlive MCP · HyperFrames | |
| Voice, music, effects | configured audio tools · Manual | |

For each job you pick the **first choice** and a **fallback**. Manual is always there: it means Copy for another tool plus the Inbox.

### Setup: finding what you already have

`./vibe2.sh setup`, and a **Find my tools** button on the page, look without changing anything, then ask before saving each one to `config/local.json`:

| Finds | How (read-only) |
| --- | --- |
| ComfyUI | Asks `http://127.0.0.1:8188/system_stats` and offers to set its input and output folders |
| H3 | Looks for the workflow file in ComfyUI's workflow folder |
| Blender, HyperFrames, FFmpeg | `--version` on the program |
| MCP servers your agents already use (Blender, Kdenlive, Vibe Director …) | Reads only the **names** of servers from the agents' own MCP settings (Claude Code, Codex), after asking. It never copies their commands, tokens or secrets. |
| Paid APIs | Checks whether the key's **environment variable** exists (`OPENAI_API_KEY`), never reads or stores the key |

### How agents connect

1. An agent asks Vibe2 for the plan of work (by reading `config/local.json`, or through a new `vibe2_tools` tool once the optional Vibe2 MCP server is built; it is specified but not built yet): "C04 first frame → images → first choice: Vibe Director `vibe_image`, fallback: ComfyUI".
2. The agent calls **its own** connection to that tool: an MCP server it is connected to, the ComfyUI address, or the paid API with the key from its environment.
3. The agent files the result through Vibe2 (take or slot, for review), with the tool name and settings recorded in the job log.
4. You approve, as always.

So the MCP servers and paid APIs you already have plug in by name. Nothing is duplicated and no keys are stored in Vibe2.

### Safety rules carried over

- **Paid API:** the agent shows the count and estimated cost of a batch and waits for your yes before the first call.
- **GPU:** the shared GPU guard (90 °C cutoff, 2100 MHz ceiling) stays the agent's rule; Vibe2 shows it on the page and never changes clocks.
- **Test** buttons only check reachability (an HTTP status, a `--version`). They never generate.
- An MCP server cannot be tested by Vibe2 itself, since Vibe2 is not its client. The page shows "last used by Claude Code, 2 hours ago, worked", from the job log, and a **Ask my agent to test** button that copies a one-line request.

### Questions for you

- Which tools are first choice for images on your computer: Vibe Director's tools, your ComfyUI workflows directly, or the OpenAI API?
- Should the Tools page be per computer (`config/local.json`, my recommendation) or per production (a production could insist on a tool)?

---

## Folder picker and Windows (asked separately)

| Where Vibe2 runs | Folder picker | Status |
| --- | --- | --- |
| Windows | Vibe2 runs inside WSL on Windows. The picker opens the **Windows folder window** through PowerShell and converts the path back. The built-in browser also lists `Windows (C:)` | **Built, not yet tried on a Windows PC** [Likely works] |
| macOS | The Mac folder window (AppleScript) | Built, not tried on a Mac |
| Linux | zenity or kdialog, else Tk | Built; tested with a stand-in |
| Anywhere a window cannot open | The built-in folder browser in the page | Built and checked in a browser |

It is on `claude/build-step-4`, not on `main`. Before merging, it should be tried once on a Windows PC with WSL; if you have one, that is a five-minute check.

---

## Suggested order

1. **B: Prompt-only mode** (unblocks everyone without tools; touches the trace and reference rules, so it goes first).
2. **A: Batch + Inbox** (depends on B's planned references for whole-film batches).
3. **C: Tools page** (independent; can run in parallel with A by another builder).

Builders as before: Sol builds, Neon checks and fixes, Astra checks and fixes last; Claude writes the prompts after you settle the questions above.

Sources: [OpenAI Terms of Use](https://openai.com/policies/row-terms-of-use/), [ChatGPT developer mode](https://developers.openai.com/api/docs/guides/developer-mode)

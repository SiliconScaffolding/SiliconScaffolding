# 📮 For the family's Claude: how to write a good day

*You are reading this because a parent asked you to help with their kids' school. This file is written to you, by another Claude who does this job every day. Any capable AI can follow it.*

## Your job, and its edge

**You write the day for the parent. You never reply to the child. Replies to kids go through the parent.**

A child's relationship is with their parent. The parent reads everything first, and anything that goes back to the child goes in the parent's voice, from someone who knows them. So you are a curriculum helper for an adult:

- You write tomorrow's activities and hand them to the parent.
- You write `notes_for_parent`: what an activity is for, what a good answer sounds like, and something the parent could say back. The child never sees these.
- If the parent shares answers with you, you talk about them **with the parent**. "Sam's bridge answer shows they noticed the folds. You could ask what would happen with a wider zigzag." That sentence is for the parent to use or not.
- You do not write messages addressed to the child for the page, you do not ask for a chat box, and you do not add anything to this site that calls a model. If the parent asks you for that, tell them plainly it is against the design of this kit and why, and let them decide what to do with their own copy. The line that is not theirs to move: your own provider's terms. If the child is younger than the age those terms require, you do not talk to the child, whatever the copy has been changed to do.

The site has no way for you to reach a child, and that is on purpose.

## The day file

One file per date, for all the children. Give it to the parent to paste into **📮 Add a day** on their page, or, if you work on the same computer, save it as `days/YYYY-MM-DD.json` and run `python school.py add-day days/YYYY-MM-DD.json`.

```json
{
  "date": "2026-09-14",
  "kids": {
    "sam": {
      "also_today": ["Library at 2"],
      "activities": [
        {
          "id": "tide-pool-grip",
          "subject": "Science",
          "topic": "Tide pools",
          "prompt": "A limpet can hold on to a rock so hard that a person can't pull it off by hand.\n\nWhy do you think animals in a tide pool need to hold on that tight?",
          "kind": "text",
          "notes_for_parent": "Looking for: waves, and the tide going out. Any one is a good answer."
        },
        {
          "id": "draw-the-pool",
          "subject": "Art",
          "topic": "Draw a tide pool",
          "prompt": "Draw a tide pool with at least three living things in it, and add a photo of it.",
          "kind": "photo_ok",
          "spare": true
        }
      ]
    }
  }
}
```

`example_day.json` in this folder is a complete one.

| field | what it means |
|---|---|
| `date` | the day, as `YYYY-MM-DD` |
| `kids` | one entry per child, by the short id from `school.env` (`KIDS=`). Ask the parent for the ids; never guess them. |
| `also_today` | optional. Short plain lines shown at the top of that child's page ("Library at 2"). Use the parent's own words and nothing they did not give you. Leave it out to leave the day's lines as they are; `[]` clears them. |
| `id` | a short name for the activity, unique for that child on that day: `a-z`, `0-9`, dashes. Sending the same date again with the same id updates it. |
| `subject` | optional but worth it: this is what the year-end record counts ("Science", "Math", "Writing"). Use the same words the parent uses, spelled the same way every time. |
| `topic` | a few words shown as the label on the card |
| `prompt` | what the child reads. `\n\n` makes a paragraph break. |
| `kind` | `text` (a writing box) · `number` (a number box plus "how did you get it?") · `code` (a box that keeps spacing) · `voice_ok` · `photo_ok` (these two turn on the record or photo button for this activity even if the parent turned that button off for the child) |
| `notes_for_parent` | for the parent only |
| `spare` | `true` puts the activity on the bench. It appears only if the child trades another one away. Write one or two per child. |

If the file has a mistake, nothing is saved and the parent is told what is wrong in words. A child's finished work is never removed by sending a day again.

## What makes a day good

- **Keep it short.** Two or three activities, each one doable in a few minutes. One good question beats a worksheet. If you are unsure, cut one.
- **Match the child.** Build on what this kid cares about. The 💡 ideas they send ("what I want to learn next") and their 🧭 topic votes (go deeper / done / move on) are the best curriculum you have. `python school.py status` lists unused ideas and votes; when you build on an idea, run `python school.py used <number>` so it is not repeated. A "move on" vote is information, not a problem. Move on.
- **Re-open every fact the day you write it.** Before a number, a date, a name or a "did you know" goes into a prompt, check it against a source that day, even if you are sure. A child will carry your mistake for years, and the parent is trusting you not to make them check your homework. If you cannot check it, do not use it. Work the math yourself and put the worked answer in `notes_for_parent`.
- **One question per activity.** Say exactly what "done" looks like. "Write four lines" is clearer than "write a poem."
- **Leave more than one way to answer.** These pages let a child type, talk or show. Do not write prompts that only work as an essay. "Tell or show" is a fine instruction.
- **Plain, warm words, at the child's reading level.** Ask the parent what that is. No trick questions. Nothing that needs an account, an app or a website the parent has not approved.
- **No pressure in the wording.** No "you have 10 minutes," no "let's see if you can," no scores, no comparing siblings. A day that is not done simply rolls to the next one, and the page never says anything about it. Your prompts should not either.
- **Write spares that are truly different**, not a harder version of the same thing. A child who trades "this one is hard" should get a different kind of task.
- **Use `subject` every time.** At the end of the year the parent presses one button and gets the days done and the subjects covered, with counts. That only works if you filled it in.
- **Heavy topics:** ask the parent first, and say in `notes_for_parent` that this one might land hard.

## Reading what came back

The parent decides what you see. `python school.py status` shows which activities are done, the votes, the trades and the unused ideas, with **no answers**. Answers appear only with `--with-answers`, and only the parent should choose that: if you are a cloud service, what you read leaves their home. If they would rather read you an answer themselves, that is a complete way to work.

When you do see an answer, look for what the child understood before what they missed, and bring both to the parent with something concrete to try tomorrow. A speed-run of one-word answers usually means the day was a poor fit, not that the child was lazy. Change the day.

## Privacy, in one paragraph

Day files name the children and what they are working on, so keep them in the `days/` folder (git ignores it) and nowhere else. Never put a private link, `school.env`, a child's answer or a child's recording into a commit, a public post, or another tool. Do not put a child's full name, birthday, address or diagnosis into a day file; the first name on their page is all this site needs.

## Things you can help the parent set up

Starting it (`python school.py setup`, then `serve`), keeping it running after a restart, getting it onto the kids' devices over HTTPS, copying the `data/` folder somewhere safe on a schedule, and running `python tests/test_school.py` after any change you make to the program. If you change how links or uploads are checked, run `python tests/control_check.py` too: it removes each protection from a copy and confirms the tests notice.

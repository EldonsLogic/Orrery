# Session log: web-062-chat-about-itself

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The demo's AI is told that a sentence about the chat itself ("can you ask me questions and I answer") is no request for a person. The finding is comment 8128328365 on #950.

- Cause, seen in the code: `SYSTEM` in `demo_ai.py` had the AI copy everything that is not about the business into `other_requests`, and `talk.py` answers each of those with "That's outside what I can do here" and keeps it for a person.
- The prompt now names what is left out: asking us to ask questions or to begin, how it works, what we need, writing in Arabic, a greeting, thanks. A real request in the same message is still copied. The prompt's version is `web-062-4`.
- As the first message such a sentence then gets the opening text. That was so already and is held by a test now.
- Later in the chat, a question or a greeting with no fact in it gets "Let's set up your business. Answer one question at a time ..." and the question again, in place of "I didn't find a new fact in that message." Both texts existed. A statement with no fact in it, and a message while a list waits for a yes, are answered as before.

## Files touched
`services/studio/demo_ai.py`, `services/studio/apphost.py`, `services/studio/tests/test_apphost_about_chat.py` (new), `services/studio/tests/test_apphost_walk.py` (one expectation: "What is this?" after the opening text), this log.

## Decisions
- None.

## Checks
- `services/studio`, in four parts, each test once: 7,182 pass (3,052 + 1,641 + 687 + 1,802), 21 of them new. 11 of the new ones failed before the change, two of these for a wrong expectation in the test itself, which was corrected.
- `check_docs.py`, `check_repo_hygiene.py` and `check_plan_independence.py` pass.

## Limits
- The AI is a stub in every test. No test proves what the real AI answers to the new prompt.
- An instruction without a question mark or a question word ("let's start", "ask me questions") that comes later in the chat still gets "I didn't find a new fact in that message."
- The Arabic was not read by a native speaker.

## Tokens or cost
Unknown.

## Next step
WEB-062: a read of 33bb8e89 to the new head by another model, and ten sentences tried with the real AI by the co-founder's side.

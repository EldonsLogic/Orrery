# Session log: web-062-sample-button

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: WEB-062

## Summary
The sample button of the online demo now sends ten facts about the company and no wish beside them, in English and in Arabic, so the first line of the answer is "Here is what I understood".

## Files touched
- web/app/messages/en.json, ar.json: the wish for a low-stock warning is taken out of `demo.chat.exampleText`. The sentence about a minimum stock for each item stays.
- services/studio/stand_in_ai.py: the stand-in also reads the number of staff ("40 people"), so it gives the same ten facts as the real AI.
- services/studio/tests/test_online_example.py: new test that the two texts hold their facts and nothing else. It fails on the texts of before.
- services/studio/tests/test_apphost_number_marks.py: its copy of the sample is now read from the web's own texts.

`try_on_linux.sh` and `online-demo-image.yml` look only for the company's name in the logs, and `load_check.py` reads the text from en.json, so they need no change.

## Checks
- Python: the example, the number marks, the load check, the rehearsal and the limits, 252 passed. Web: demo and message tests passed.
- The built pages with the stand-in, both languages: ten facts, then "Your plan is ready".
- The same pages with the real AI, three times in each language, each with a new sign-in: ten facts each time, the country among them, 3.8 to 4.4 seconds from the press to the answer, no line about something outside the chat's job.

## Decisions
- Eldon, 2027-01-01: the two texts are changed, and up to USD 0.50 may be spent to try them with the real AI.

## Tokens or cost
Real AI: 6 calls, USD 0.1317.

## Next step
WEB-062: the partner's side takes this branch into the online demo and presses the sample button once in each language.

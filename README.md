# Voice Notes

Paste a question, get a short spoken answer in simple Afrikaans to send on WhatsApp. Or paste any text and have it read aloud.

**To answer a question:** paste it under **Question** (any language) and click **Answer in Afrikaans**. The answer is written for a listener of about 80, then turned into a voice note. Read it before you send it: you can edit the text and click **Make voice note** again.

**To read text aloud:** paste it under **Text to read aloud**, pick a voice in the same language and click **Make voice note**.

Then **Play** it to check, click **Copy for WhatsApp**, and press Ctrl+V in the chat.

**On a TV or from across the room:** use **A+** and **A-** at the bottom right, or Ctrl and + or -, to change the text size. From one and a half times up, the app opens full size. It remembers your choice.

Files are kept in `Downloads\Voice notes`. WhatsApp names and times, `*bold*` marks and emoji are left out of the speech.

## Setup on another PC

Windows with Python 3.12: `python -m pip install -r requirements.txt`, then run `pythonw voice_notes.py`.

Answers also need [Claude Code](https://claude.com/claude-code), signed in with `claude auth login`. Each answer counts towards that account's usage. Claude can search the web for an answer and has no other access to the PC. The instructions it follows are in `answers.py`, including that the listener lives in Scotland.

It needs the internet: questions go to Claude, and the text goes to Microsoft's speech service through `edge-tts`. If the speech stops working while you're online, run `python -m pip install --upgrade edge-tts`, because the service changes from time to time.

Tests: `python -m unittest`

## Licence

[MIT](LICENSE)

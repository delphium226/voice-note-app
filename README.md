# Voice Notes

Paste text, get an MP3 to send on WhatsApp.

1. Copy the text, open **Voice Notes** from the desktop and click **Paste**.
2. Pick a voice and speed, then click **Make voice note** (or press Ctrl+Enter).
3. **Play** it to check, click **Copy for WhatsApp**, and press Ctrl+V in the chat.

Files are kept in `Downloads\Voice notes`. WhatsApp names and times, `*bold*` marks and emoji are left out of the speech.

## Setup on another PC

Windows with Python 3.12: `python -m pip install -r requirements.txt`, then run `pythonw voice_notes.py`.

It needs the internet: the text is sent to Microsoft's speech service through `edge-tts`. If it stops working while you're online, run `python -m pip install --upgrade edge-tts`, because the service changes from time to time.

Tests: `python -m unittest`

## Licence

[MIT](LICENSE)

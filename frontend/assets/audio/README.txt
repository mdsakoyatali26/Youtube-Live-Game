OPTIONAL custom audio (the live screen has no voice / speech at all - only music and sound effects).

By default the background music and every sound effect are SYNTHESISED in the browser, so there is no
audio file that YouTube could claim. To use your own, drop files here - they are detected automatically:

  background.mp3                              looping background music (calm, no vocals)
  whoosh.mp3  tick.mp3  lock.mp3              new question / last-seconds tick / answers locked
  correct.mp3  timeout.mp3                    right answer shown / nobody answered in time
  pop.mp3  celebrate.mp3  fanfare.mp3         party popper / festive jingle for the winner card / short sting

Copyright-free sources: the YouTube Audio Library (free to use in YouTube videos and streams) and music
you made yourself. For anything else check that the licence allows monetised live streams, and keep the
licence/attribution text for every file.

welcome_live.mp3 (in frontend/assets/, one folder up) is the ~61 s "Start Live" welcome audio. It is NOT a sound effect:
it plays once together with the opening animation (see README, section D3). Without that file there is simply no opening.

Volume and switches (add to the live screen URL):  ?vol=0.6   ?music=0   ?nosound=1

OPTIONAL custom audio. During the game the live screen has no voice / speech - only music and sound effects.
(The only exception is YOUR welcome audio for the Start Live opening: frontend/assets/welcome_live.mp3, one folder up. See README step D3.)

By default the background music and every sound effect are SYNTHESISED in the browser, so there is no
audio file that YouTube could claim. To use your own, drop files here - they are detected automatically:

  background.mp3                              looping background music (calm, no vocals)
  whoosh.mp3  tick.mp3  lock.mp3              new question / last-seconds tick / answers locked
  correct.mp3  timeout.mp3                    right answer shown / nobody answered in time
  pop.mp3  celebrate.mp3  fanfare.mp3         party popper / festive jingle for the winner card / short sting

Copyright-free sources: the YouTube Audio Library (free to use in YouTube videos and streams) and music
you made yourself. For anything else check that the licence allows monetised live streams, and keep the
licence/attribution text for every file.

Volume and switches (add to the live screen URL):  ?vol=0.6   ?music=0   ?nosound=1

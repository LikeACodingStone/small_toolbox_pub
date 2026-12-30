# Audio08_Gtp5Player

PyQt5 Guitar Pro player (GP3, GP4, GP5, GPX, GP). It shows the score and tab and
plays them. It does not edit files.

## Run

    ./run_linux.sh [song.gp5]

From the toolbox: on `main`, `./package.sh Audio08 --setup`, then choose
`Audio08_Gtp5Player`.

## Use

- Open file, Open folder, or drop either one on the window
- Space: play / pause
- Click a note to start there; drag over notes to select a section, tick Loop
- Delete: select a song in My songs, then press Delete at the top. The checkbox
  "Delete the file from the hard disk" is ticked by default and deletes the file for
  good; untick it to only remove the song from the list. Open the folder again to
  list removed songs again
- Track buttons: show the track; M mute, S solo, slider volume

The song folder, last song, text encoding, removed songs, zoom and window size are saved in
`~/.config/small_toolbox/Audio08_Gtp5Player.ini`.

## Credits

Score rendering, file import and synthesizer: [alphaTab](https://alphatab.net)
(MPL-2.0, `web/vendor/LICENSE`). Music font: Bravura (OFL). Sounds: Sonivox
(`web/vendor/soundfont/`).

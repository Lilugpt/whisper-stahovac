Volitelná složka pro přenositelné binárky (Linux i Windows)
===========================================================

Aplikace přidává tuto složku na začátek PATH a má v ní absolutní přednost
před systémovými programy. Můžeš sem volitelně vložit:

- Windows: ffmpeg.exe, yt-dlp.exe, deno.exe (nebo node.exe)
- Linux:   ffmpeg, yt-dlp, deno (nebo node)

Nic sem vkládat NEMUSÍŠ — aplikace si ffmpeg automaticky najde buď v systému,
nebo použije balíček imageio-ffmpeg a yt-dlp z Python prostředí.

# Personal URL and document dispatch

`linkhandler URL` chooses an application from the URL host or file extension.
`wl-handler URL` and `dmenuhandler URL` show the maintained application chooser.
Omit URL to use the clipboard. The chooser can also request typed input when the
clipboard is empty. Existing Hyprland Shift+Super+F7 continues calling dmenuhandler.
No keybindings, MIME defaults or user theme settings are changed.

All three entry points use open.py. The copy workflow links absent local commands
without replacing existing user files. The separate guarded update migrates only
reviewed originals of these personal entry points.

## Retained behavior

- Automatic routing retains MPV for video, nsxiv for images, Zathura for PDF/CBZ/CBR,
  the terminal editor for other local files and the configured browser for other
  URLs. Remote audio uses the established qndl curl queue. Local audio opens MPV.
- The menu keeps copy, ytf, feh, wallpaper, Zathura/text editor/browser/lynx and
  all MPV modes. Both yt-dlp queue choices and direct downloads use qndl.
- TERMINAL, BROWSER and EDITOR support quoted executable paths and literal options.
  Clipboard and URL content are argv values, never generated shell programs.
- Wofi is preferred, with dmenu fallback. Cancellation has no application effect.

## Download lifetime

Only HTTP(S) is used for remote document/image/wallpaper downloads. Redirects
remain HTTP(S), credentials in URLs are rejected, and failures do not launch a
viewer. Curl uses a 15-second connection deadline, 120-second total deadline and
128 MiB ceiling. Local files and local file:// URLs open directly.

Remote documents have separate private temporary directories. The dispatcher
waits for the selected viewer to finish before deleting its input. This deliberately
replaces the old background viewer/private-file leak with a supervised lifetime.
Interactive applications have no arbitrary lifetime deadline. In Hyprland the wallpaper action uses the existing awww controller, then
refreshes the Wallust palette and desktop. Both chooser entries target all
outputs. wl-handler and the standalone setbg launcher also remember the image at
~/Wallpapers/bg. The standalone launcher retains directory selection for LF
and nsxiv. Other Wayland sessions retain their legacy wallpaper route. A selected application that forks away from its launcher
must retain its own input; Zathura, nsxiv and feh normally remain foreground.

Wallpaper inputs persist in an owner-only content-addressed cache at
$XDG_CACHE_HOME/4ndr0tools/dispatch (default ~/.cache/4ndr0tools/dispatch), since
setbg may retain a symlink to its input. Repeated identical inputs share a cache
entry. The updater does not delete this runtime cache, wallpaper links or data.

Required providers depend on the chosen action. Missing programs produce a named
error. The installer neither installs packages nor opens applications. Application
launching and downloads remain normal user actions after installation.

The image menu uses feh with mtime sorting, stable resort focus, tap zones and the selected start image. Feh discovers the selected image’s directory from --start-at. The text action asks GIO to launch the installed text.desktop from XDG application directories; if no entry exists, it uses TERMINAL and EDITOR. A failing desktop entry is reported, never silently replaced. PDF uses Zathura.

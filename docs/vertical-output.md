# Vertical caption export

On the Qt **Burn subtitles** page, choose a 9:16 preset and click **Export vertical MP4**. The current video and SRT become a single 1080×1920 square-pixel H.264 MP4, with AAC stereo audio when present and captions burned in. The export uses the center of the frame, does not track subjects, and does not alter the source clip or SRT. Choose **None** or an existing preset for original framing. The existing automatic burn and Tk paths remain at source resolution.

The presets rewrap captions for the narrower frame without changing cue timing. The character count is a target (Arabic counts letters and digits, not spaces, punctuation or marks). SubFlow measures each candidate line with the same font and FFmpeg/libass renderer used for the burn. A line can be longer than the target if its ink fits inside the rails; measured width and the band's line capacity determine whether the layout fits. The caption band takes the quarter of the clear area nearest the selected edge, leaving the rest available for the subject. The line capacity is calculated from the band's height, font size, and border allowance. SubFlow checks the same limit both before starting an encode and in the delivery report. If a cue won't fit, shorten or split it, choose a smaller font, or try another preset. The placement preview is a guide to the caption position, not a preview of the clip's crop.

## Layout reference

| Preset | Font | ASS size at 1080×1920 | Default position | Character target | Minimum margins (left / right / top / bottom) |
| --- | --- | ---: | --- | ---: | --- |
| TikTok | Arial | 54 | Lower safe band | 16 | 320 / 320 / 280 / 720 |
| Instagram Reels | Segoe UI | 52 | Lower safe band | 20 | 245 / 245 / 305 / 720 |
| YouTube Shorts | Arial | 50 | Lower safe band | 23 | 96 / 230 / 325 / 720 |

The bounds are starting points, drawn inward from typical ad guide overlays. They are not guaranteed organic-player safe zones. The TikTok margins cover either the LTR or mirrored RTL action rail for a standard in-feed layout. Live UI can vary by device, caption length, expanded menus, links, or other controls. Always check the app preview if framing or overlays matter.

- [TikTok Ads Manager: Auction In-Feed Ads, with LTR and RTL template downloads](https://ads.tiktok.com/help/article/tiktok-auction-in-feed-ads?lang=en)
- [Terrads: Meta Ads Guide safe-zone measurements and source links](https://terrads.com/blog/meta-safe-zones-are-percentages)
- [Google Ads Help: vertical video safe-zone overlay and specifications](https://support.google.com/google-ads/answer/13547298?hl=en)

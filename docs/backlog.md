# Agent Voice backlog

## Next sprint — completed in 0.9.0

- [x] **Background translucency controls in Settings.** Add sliders in the preferences pane to adjust the white Chat background and the black Speaking floating-bar background independently.
  - Show the selected opacity percentage and preview changes live.
  - Save the values across app restarts; retain the current appearance as the default.
  - Keep text and controls readable as background opacity changes.
  - Keep the Settings pane itself fully opaque.

- [x] **Consistent, comfortable chat typography.** Review Bilbo's response styling so plain-text and Markdown replies feel visually consistent and easier on the eyes.
  - Investigate the reported font differences between plain-text responses and rendered Markdown.
  - Unify body font, size, weight, line spacing, and paragraph spacing across response types.
  - Keep headings, emphasis, lists, and code distinguishable while matching the chat window's overall presentation.
  - Preserve the matching body-text size of responses and the input prompt.

- [x] **Simpler settings access and app opening.** Make Settings discoverable through a discreet, minimal hint in the chat window and standard macOS behavior.
  - Show a subtle “Settings · ⌘,” hint in the chat window; Command + comma opens the configuration pane.
  - Remove the right-click menu entries for opening Settings or entering Chat; retain notification snooze/close actions.
  - Opening Agent Voice from Applications, including clicking its app icon while it is already running, should open the Settings pane by default.

- [x] **Thinking state, response transitions, and adaptive chat height.** Explore a minimal loading treatment consistent with the app's theme, then implement the chosen interaction.
  - When a request starts, clear the previous response from the visible reply area and show a distinct thinking/loading indicator so stale text cannot be mistaken for the pending answer. Preserve conversation history internally and keep the input usable.
  - On a new response, rapidly dissolve any outgoing reply or loading treatment, then smoothly and briskly reveal the incoming response with an upward scrolling motion. Coordinate the animation with window resizing so the layout does not jump.
  - Grow the window as needed for incoming replies, keeping its bottom edge anchored. Retain the largest required height reached during the open chat session rather than shrinking between shorter replies.
  - Cap automatic window growth at half the available display height; longer responses scroll within the reply area while the input remains accessible.
  - Preserve vertical manual resizing. If the user lowers the height, respect that choice for subsequent replies rather than immediately expanding it again; reset automatic sizing when chat is reopened.
  - Handle streaming, errors, cancellation, and rapid consecutive requests without leaving a stuck loading state or revealing an outdated response. Respect Reduce Motion with a simpler transition.


Validation: native app compiled and signed; all 31 Python client/support tests
passed; synthetic native interaction checks passed. Five isolated previews were
visually checked (Appearance, Thinking, response arrival, long reply, and login
with multiline input). No microphone capture, real Wispr keystrokes, or model
inference was used for this UI release.

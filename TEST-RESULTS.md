# Validation and critical review

26 December 2026 | Corvus desk clock v0.2

## Passed

- **21/21 automated tests** (18 application tests plus 3 using the manufacturer's pure buffer-packing method). No physical display was attached.
- All 4 reference PNGs are exactly **480 × 280, mode L**, with the exact four grayscale input values **0, 128, 192, 255**. No intermediate colours, dithering or extra pixels.
- The rendered images were visually reviewed enlarged and as an actual-size A4 paper proof. I revised the weather icons, railway temperature/condition spacing, and weather age indicator after inspection; initially "Partly cloudy" was clipped in the Railway face.
- Checked the command-line entry point with each layout, an offline run, invalid full-refresh interval, and multiple edge cases (midnight, changing dates, negative temperatures, all weather icon classes, stale/unavailable weather, lengthy labels/messages). Long notices show an ellipsis rather than spilling into other sections. GMT/BST conversion tested.
- Real Open-Meteo request succeeded (26 December); saved the response, rendered the live frame, then reused the cache. Also tested simulated network failure, malformed responses, cache expiry, location changes and midnight before finalising.
- Read the Waveshare 3.7-inch HAT driver and example. The optional pure-method tests used `epd3in7.py` blob SHA `37685680b512f871d7fa1d258596753c43a1a931` and verified **33,600-byte** packed images, all four different grey codes, and the expected landscape corner mapping.
- Hardware call order and cleanup are tested using mocks: init(0), getbuffer_4Gray, display_4Gray, sleep; cleanup attempted on initialization/display errors. No actual GPIO writes were made here.
- Optional IMAP bridge tested using simulated headers, accepted/wrong sender, old/irrelevant messages, expiry, and read-only INBOX selection/BODY.PEEK. No real account was accessed and no email was sent.
- Python compilation succeeded. The 1:1 paper proof is a single A4 page and has an 81.12 × 47.32 mm active-image placement for each face and a 50 mm scale bar.
- Added Terminal: full monospace typography, prompt-style text, tested the same CLI and all regression tests; verified the other three default PNGs are unchanged byte-for-byte.

## Remaining limitations

- Four-grey full refresh every 180 seconds plus update time is a conservative choice, not accurate to the minute throughout the interval. Waveshare's fast partial example is black-and-white only. We need real-panel experiments before selecting a fast mode safely. No unsupported waveform tweaks.
- A bright monitor does not reproduce reflective e-paper contrast. Print the proof at actual size and judge the physical panel in normal desk light. Instrument is the best starting face; Railway's weather is less prominent; Almanac's fine type and lower-right message column are less legible at distance.
- The on-screen temperature is outdoor model data; an actual room sensor is a separate project. The message slot is a convenience only, not a replacement for phone reminders.
- The mail adapter uses a simple sender/subject filter, not verified sender authentication. Actual mailbox credentials and polling setup have not been configured. Use a dedicated mailbox, non-sensitive short messages, and no emergency reliance.
- On 29 December the 21 tests passed on the actual Pi Zero 2 W. The vendor demo and live four-grey terminal display worked, and the systemd service was observed active and enabled. The GitHub preparation changes (example location, explicit mail sender and terminal title) are checked separately below.

Run the tests from the project directory as described in README.md. Check the physical display using the vendor's official demo first.

## Repository preparation (29 December 2026)

- 18 application tests passed after anonymising configuration and updating the terminal title. Three optional vendor tests were skipped in this run because the manufacturer driver was not supplied; all 21 had passed on the Pi earlier that day.
- Regenerated all four preview PNGs, comparison and print proof using the repository source.
- A sample systemd unit is supplied; adjust the path and user before installing.

## Configurable terminal identity (29 December 2026)

- Automatic hostname (override optional) and optional IP line added. 22 application tests passed, including hostname overrides, route-table discovery, isolated LAN fallback, unavailable address handling, and CLI/config toggles. The three vendor-packing tests were skipped because the vendor driver was not supplied for this run.
- The new terminal preview contains only fictional demo data. The IP line is within the unused space under the date; no other face changes. Real Pi hardware was not modified or retested for this update.

## Terminal daylight footer (1 January 2027)

- All 31 automated tests passed (28 application tests and 3 vendor buffer-packing tests using the same Waveshare driver blob SHA `37685680b512f871d7fa1d258596753c43a1a931`).
- New coverage verifies the default daylight footer, optional message mode, the WX timestamp position, missing and invalid solar values, local DST-aware time handling, old cache compatibility, and avoiding yesterday's sunrise/sunset after midnight.
- The real Open-Meteo request for a general Isle of Wight location returned 08:06 sunrise and 16:10 sunset on 1 January; the actual CLI rendered a 480 × 280 frame correctly. No private configuration or live weather cache is included in the repository.
- Visually reviewed the native Terminal preview with and without the IP line. The other three faces remain pixel-identical to the previous committed preview. Regenerated the four-face comparison and A4 print proof.
- No physical display refresh was attempted for this update; existing 180-second hardware and 900-second weather intervals remain unchanged.

## Optional Cuculus mascot (1 January 2027)

- The static cuckoo avatar is bundled in full colour (transparent 512 × 512 PNG) and as a high-contrast 52 × 52 grayscale PNG using exactly the Waveshare palette. The avatar is opt-in, off by default, and does not require network access.
- All 36 tests passed on the cloud computer, including the four new application tests and the vendor packing test for both optional mascot modes. The standard terminal screen and other layouts remain unchanged when the switch is off. A missing asset falls back to the standard screen.
- Visually inspected the two footer modes. No physical Pi or panel changes were made.

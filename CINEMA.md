# Cinema theme

Cinema is the default theme since Movie Roulette v6.0.0. You can [switch to Modern (HeroUI)](#switch-themes) in any browser. Both themes use your existing media servers and integrations.

## Find your way around

| Destination | What you can do |
| --- | --- |
| Discover at `/` or `/discover` | Shuffle within your filters, go back to a previous pick, choose a finish time, save a movie, watch a trailer or select a player. |
| Library at `/library` | Browse, search and filter the active library. Use Saved for a shortlist. Shuffle picks one film from the current results. |
| Random grid at `/grid_view` | Get a screen of random picks, starting with unwatched movies. Filter by watch status, genre, year and content rating. Select a poster for details, bookmark it, or use its play button. |
| Collections at `/collections` | Search franchises and movie titles, choose a random collection, and review watched, available, missing and requested entries. Select a poster or title to open Cinema movie details. Play, rewatch or request a movie from there. Bulk requests ask for confirmation. |
| Requests at `/requests` | Search TMDb, see which titles are in the active library, request a missing film, and revisit recent submissions. |
| Watch Tracking at `/settings#tracking` | Choose SIMKL, Trakt or Watchlo and connect your account. Only one provider is active at a time. |
| Request settings at `/settings#requests` | Configure Seerr or Ombi and choose the provider for each media server. |
| Poster at `/poster` | Display the original now-playing poster and screensaver. |

In Library, **Random grid** opens a separate selection. **Shuffle grid** or **N** deals another set, avoiding the last screen when there are enough matching movies. The grid uses the same viewer and cache as Library. Each draw retrieves up to 48 cards to accommodate resizing. The **Library** back link and **Library** in the menu restore your previous shelf and filters. **Enable Grid View** under Settings → Features controls the shortcut. Modern retains its own grid.

On Discover, a gold **!** above the synopsis warns you about earlier unwatched movies and other missing entries in the same collection. The red badge counts each movie once. Open it to see the release order, play an earlier movie, or request missing titles. Watched titles from your library or active tracker are excluded. When there is no warning, the collection is still available below the credits.

On a phone, dialogs open from the bottom edge. Swipe down or tap **Close** to put one away. After you remove a saved movie or clear your recent picks, choose **Undo** in the notice to get them back.

In Collections, closing a movie returns you to its poster or title. **Esc** closes one dialog at a time. A successful request updates the movie, collection totals and remaining bulk request count together.

Movie Roulette only submits requests when you choose to send them. You can search without connecting a request provider. The Recent list holds up to 24 different movies submitted successfully **through Movie Roulette**, per viewer and library. Requests made elsewhere can still appear in provider status checks. With authentication disabled, viewers use a shared library and history.

The settings page saves changes automatically. A small notice identifies what was saved. A successful save means the setting was written. Use the connection check in the relevant section to verify credentials. Environment-controlled settings and account permissions still apply.

**Watch Tracking** and **Requests** each have one settings tab. **Integrations** keeps the version check and custom TMDb key. The **Requests** link in the main navigation opens movie search and your recent requests. It is separate from the provider settings.

## iPhone Duo and the Home Screen app

On the iPhone, open your Movie Roulette HTTPS address in Safari. Use **Share → Add to Home Screen**, turn on **Open as Web App** and tap **Add**. Launch the icon from the Home Screen. See [Apple’s installation steps](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/27/ios/27). A loopback address on the Docker host is only available on that host. Use a phone-accessible address for your installation.

The app rotates with the available screen. Cinema uses the space left by the status bar and the Home indicator. It keeps the current movie, open dialogs, filters and playback position as you move between screens in the same window. In the Library, a visible movie anchors the grid when the number of columns changes.

| Screen | What changes |
| --- | --- |
| Closed, portrait or a narrow window | The poster sits beside the title. Watch and Shuffle appear above the synopsis. The installed app puts tabs along the outer edge when they fit. |
| Closed, landscape | Navigation moves to the top. The poster and actions share a row. |
| Open flat | The grid expands to fit the display. In landscape the installed app puts tabs along the outer edge. |
| Partially folded like a book | The left pane holds the pick or filters. Suggestions and results scroll on the right. |
| Partially folded like a laptop | The top pane holds the pick or controls. The lower pane holds results. Playback stays above the fold. |

In folded portrait and unfolded landscape, **Side navigation** puts the page controls, five tabs and Search on the right edge. When the system strip is on the left, the controls follow it. Opening a dialog replaces the tabs with that dialog’s controls. Look for **Close** near the top and **Back** or the collection arrows near the bottom. If the browser can’t place the controls outside the panel, **Close** stays beside the title.

On Discover and Library, **More** (•••) opens recent picks and the available device, settings or account controls. On the cover, use the category picker under **Settings** to switch sections. Search is the magnifier below the tabs. To keep horizontal navigation on this device, turn off **Settings → Features → Display → Side navigation**. Browser tabs and smaller windows keep the horizontal bars.

With **Watch Together** turned on in Settings, **Watch together** on the start screen opens the filters with a list of people. Choose one or more, then pick from movies nobody has seen or movies on everyone's Plex watchlist. Both show how many movies they hold. People need to sign in to Movie Roulette once before it knows what they have seen. The names appear next to the pick; select them to change the group.

On Discover, the sliders open **Filters**. After a second pick, **Previous pick** appears below the sliders on the side rail. On shorter screens and in horizontal layouts it sits beside **Shuffle**. To choose from several earlier movies, open **Recent picks**.

Tap a director, writer or actor to open their filmography. In Book, the list stays on the left with the biography or selected film on the right. When the fold runs across the display, the list stays above the fold and the details below it. On a phone, or on a narrow or stacked pane, use the sliders beside Search for role, sort, availability and watch status.

In vertical Book mode, called **Tabletop** below, the poster, title and movie facts stay above the fold. Use the controls and scroll through the synopsis, credits and **More picks** below. Tap **+** beside Cast to open the full list above the fold. In side-by-side Book mode the list opens over **More picks**. Search by actor or character, then tap **Close** to return to the same movie.

Open a collection from the warning on Discover or from Collections. In Tabletop, browse the films above the fold and see the collection overview, progress and actions below. Tap a film to replace the overview with its details. Close the details to return to the collection.

The back arrow returns to the biography in a split or to the film list on a single screen. **Close** returns to the original page. In Random Grid and Requests, movie details open opposite the results. Use **Back to Library** from Random Grid to return to your filters.

On the open display, tap **Layout** (the two-column icon). **Automatic** follows the screen and any fold information the browser provides. **One screen** keeps a continuous view. **Split at fold** uses two panes even if the browser supplies no sensor information. In that case Cinema estimates the fold at the midpoint. The choice is saved on this device. Closing the phone or using a narrow window returns to one pane automatically.

Safari 27.1 introduced the fold sensors as a developer preview. If Automatic stays on one screen when you bend the phone, use **Split at fold**. No feature flags are needed for that option. See [WebKit’s notes on iPhone Duo and viewport segments](https://webkit.org/blog/18486/webkit-features-for-safari-27-1/).

On the unfolded display, the installed app centers a short read-only summary on the same line as the system clock. Library and Collections show filtered counts, Requests shows the service, Settings shows the section, and Poster shows playback progress and time left. In book mode the two parts sit on either side of the fold. Discover keeps its artwork. The summary disappears on the cover screen and when the system leaves too little room above the toolbar. iOS draws the clock and status indicators.

Opening a collection keeps the dialog inside the visible screen as the keyboard moves. Select a movie to read its details across the fold. Use the arrows on the side rail, or beside the title in a split with horizontal navigation, to step through the series. These controls also work from Discover’s collection warning. Closing a film returns to its poster. Closing the collection returns to your place in the results.

In the installed app, **Poster** opens in the same window. Tap the display to reveal **Back**. It hides again after a few seconds.

If you lose connectivity, the offline page lets you retry the current address. Movie browsing, requests and playback still need a working server connection. The service worker saves public assets only.

## Picture and playback

In **Settings → Features → Display → Movie backdrop**, choose **Faded** for the original artwork at 22% opacity, **Soft glow** for the diffuse blur from Modern, or **Cinema** for the sharper default. Each account has its own choice, on every device. With sign-in off, each browser has its own. It affects Discover and the movie detail dialog. Modern and the full-screen poster keep their own artwork.

**Poster Wheel** in the same section spins posters past a pointer before each pick opens. The movie is drawn first, so your filters and the shuffle order stay the same. Click the wheel or press a key to skip it. Movies you choose yourself open directly. Each account has its own choice. With sign-in off, the switch applies to everyone. The wheel stays off on devices set to reduce motion. `SHOW_PICK_WHEEL` sets it for everyone and locks the switch.

**Wheel Sound** adds a tick as each poster reaches the pointer, ending with the pick. It is off until you turn it on, and each account has its own choice. Browsers only allow sound after a click or key press, so a wheel that starts by itself while a page opens can stay silent. `PICK_WHEEL_SOUND` sets it for everyone and locks the switch.

**Now Watching Card** in the same section controls the card on Discover. Start or pause a movie to see the title, elapsed percentage, time remaining, details and share action. A media account sees its own session. Local accounts and installations without sign-in use the primary server owner. When that viewer has no active movie, the card stays hidden. An administrator can set the default with `SHOW_NOW_WATCHING_CARD`. If set in the environment, that value takes precedence.

**Load Movie on Page Start**, **Movie Title Logos** and **Mobile Description Truncation** are personal too, in both themes. Accounts that haven't chosen use the value set before the update. With sign-in off, the switches apply to everyone. `LOAD_MOVIE_ON_START`, `ENABLE_MOVIE_LOGOS` and `ENABLE_MOBILE_TRUNCATION` set them for everyone and lock the switches.

**Poster** uses the separate **Poster Users** lists and display priority under **Settings → Features**. Select the people whose playback should appear on the display. The progress line follows the selected movie's position, including after a seek or a resume, and holds its position while paused. A screensaver has no playback position.

### Apple TV

1. Wake the TV and open **Settings → Clients → Enable Apple TV → Configure Apple TV** as an administrator.
2. Select a detected Apple TV. If the list is empty, enter the local IPv4 address shown under **Settings → Network** on the Apple TV. You can leave **Device ID** blank.
3. Choose **Start pairing** and enter the PIN displayed by the TV. A successful pairing saves its connection details.

With Plex, a paired Apple TV is always listed under **Watch on a device**, even when it is off or Plex no longer offers **Advertise as Player**. Movie Roulette wakes the TV, opens the movie in Plex, presses select and checks with your server that it started. The panel shows the current step. This can take up to a minute if the TV was off. The movie plays under the profile that is active on the TV. If Plex is already playing there, nothing is interrupted. If the TV advertises itself to Plex, Movie Roulette uses that connection instead.

**Rename** under **Settings → Clients** changes the name shown in Movie Roulette. **Delete** removes the Apple TV and its saved pairing.

Automatic discovery uses multicast DNS. If the host or Docker network filters multicast, a direct address can help. The container still needs a route to the TV. The [pyatv discovery guide](https://pyatv.dev/support/scanning_issues/) lists further network checks. Cinema reads structured discovery results so it can recognize different 4K model names. For custom clients, the pair and cancel routes now use POST requests with CSRF protection. The browser handles this automatically.

## How your library loads

**Settings → Cache** shows the server caches, movie counts, refresh status and file update time when available. The file timestamp records a cache write. It does not record every visit to Discover.

| Library | Source and refresh behavior |
| --- | --- |
| Plex | Cinema and Modern use the same cache manager and the current viewer's all-movies and unwatched files. The shared files are `plex_all_movies.json` and `plex_unwatched_movies.json` under `/app/data`. A missing cache starts a background build. With a populated cache the picker opens immediately. The in-memory index is reused for up to five minutes and rebuilt when the underlying cache changes. |
| Jellyfin and Emby | Cinema pages through the active viewer's movies and watch status. It reuses that list in memory for up to 90 seconds. Refreshing the server's movie cache invalidates the list. The server cache supports matching across the library. |
| Watch Tracking | Local watch history from the selected Trakt, SIMKL or Watchlo account is merged with the library. Browsing does not trigger a separate tracking request for every movie. |
| Collections | Each viewer and media server reuses its own index. A compatible list stays available during background refreshes. Missing series information comes from TMDb. Details, artwork and request status may load separately. |

Changing the layout or rotating the phone leaves that index alone. The server checks existing collection caches five minutes after startup and then every 12 hours. If there is no compatible list, for example after switching trackers, the page shows the current step and counts during a build. It checks progress over HTTP even if live updates are unavailable. Other tabs join the same build.

## Switch themes

Open **Settings → Features → Display → Theme** and choose **Cinema** or **Modern**. Cinema has a wide movie backdrop, shelves and fold-aware navigation. Modern uses HeroUI’s glass card and aurora. In Cinema you can also choose **Modern theme** at the bottom of Discover or Library. If an administrator turned Settings off, Modern has a **Cinema theme** button at the bottom of Library. Library and Requests work the same in both themes and use the look of the one you chose. A movie picked in Library opens on the main page of that theme.

Each account keeps its own theme, on every device. The sign-in page uses the theme of whoever used the browser last. With sign-in off, the `movie_roulette_view` cookie stores the choice in each browser for a year, and the old value `original` opens Modern. Cinema is the default until someone chooses, unless you set `CINEMA_MODE=false`. The plain layout and its separate `USE_HEROUI_THEME` toggle have been retired. Existing settings files need no edits.

### Homepage Mode

Choose **Preview widget** under **Settings → Features → Display → Homepage Mode** to see a sample from your own library without changing the home page. The preview opens at `/?preview=homepage` in a new tab.

Administrators can enable **Homepage Mode** or set `HOMEPAGE_MODE=true`. Embed `/` in the dashboard. It always opens in **Modern (HeroUI)** with a random unwatched movie, poster, credits and full description. It has no playback controls, menus or links. The widget loads automatically, including when **Load Movie on Page Start** is off. It waits while the library builds.

The widget affects the home page for everyone. Visit `/settings#features` to turn it off and return to your saved theme. The interactive main page remains available at `/discover`, in the theme you chose.

### Keyboard shortcuts

Press **?** on Discover for the available shortcuts. **/** searches the library, **F** opens filters, **N** picks a movie, **P** goes back, **S** toggles Saved, **H** opens recent picks and **Esc** closes a dialog. In search, the arrow keys move through the results and **Enter** opens one. Shortcuts depend on which features are enabled.

## Build from source

The [published images](README.md#container-images) include Cinema. To build your own from the project directory, use the commands below. They keep the data in a separate local volume and listen only on this computer.

```sh
docker build -t movie-roulette:local .
docker volume create movie-roulette-cinema
docker run --name movie-roulette-cinema -d --restart unless-stopped \
  --mount type=volume,source=movie-roulette-cinema,target=/app/data \
  --publish 127.0.0.1:4000:4000 movie-roulette:local
```

Open [Movie Roulette](http://127.0.0.1:4000/). The health endpoint at `/healthz` checks the web worker independently of the media servers. Use one Gunicorn worker for the in-process Socket.IO sessions and cache workers.

For an upgrade, stop writes and back up the entire existing data directory first. Start this build with a separate copy of the data and the same environment configuration. Keep the prior image and volume together for rollback. Startup migrates cached Plex artwork URLs from v5.5.7 and older. Do not mount the same writable data folder into two running instances.

## Data and connections

- Saved movie IDs and recent request display details live in `saved_movies.sqlite3` and `request_history.sqlite3` under `/app/data`. Include these files with the existing settings, user files and caches in backups.
- Collections uses TMDb movie IDs to discover franchises. Title search sends the search terms to TMDb. Artwork, trailers, tracking, Watch Together, updates and movie requests can contact their respective providers.
- The service worker caches public static files and an offline page. Pages for signed-in viewers, API responses and private library artwork are excluded.
- Changes to the active media server or viewer can invalidate an open tab. Reload the page before trying a blocked action again.

## Verify the build

Run the following from the checkout after building the app image. The test runner adds pytest separately. All three commands that start tests use isolated storage and offline loopback fixtures.

```sh
docker build -f tests/Dockerfile --build-arg APP_IMAGE=movie-roulette:local -t movie-roulette:runner .
docker run --rm --network none --tmpfs /app/data -v "$PWD/tests:/app/tests:ro" \
  movie-roulette:runner python -B -m pytest -q -p no:cacheprovider --ignore=tests/test_secret_exposure.py tests
docker run --rm --network none --tmpfs /app/data -v "$PWD/tests:/app/tests:ro" \
  movie-roulette:local python -B -m unittest tests/test_secret_exposure.py
docker run --rm --network none --tmpfs /app/data -i movie-roulette:local python - < tests/docker_smoke.py
```

The credential suite needs its own process with empty data. Browser checks use synthetic libraries and Flask fixtures. In an isolated Python 3.12 environment, run the following.

```sh
python -m pip install -r requirements.txt pytest playwright
python -m playwright install chromium firefox webkit
RUN_BROWSER_TESTS=1 MOVIE_ROULETTE_BROWSERS=chromium,webkit,firefox \
  python -m pytest -q tests/browser tests/test_settings_ui.py
```

The optional settings tests use Chromium. To save fixture screenshots, set `MOVIE_ROULETTE_CAPTURES` to a private output directory before running the browser checks.

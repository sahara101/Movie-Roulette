# Movie Roulette

Movie Roulette helps you pick a movie from Plex, Jellyfin, or Emby. It supports cinema poster mode, watch tracking, movie requests, and device control.

[![Release](https://img.shields.io/badge/release-v6.0.0-blue)]()
[![Docker Pulls](https://img.shields.io/docker/pulls/sahara101/movie-roulette)](https://hub.docker.com/r/sahara101/movie-roulette)
[![GHCR Downloads](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fipitio.github.io%2Fbackage%2Fsahara101%2FMovie-Roulette%2Fmovie-roulette.json&query=%24.downloads&label=GHCR%20Downloads)](https://github.com/sahara101/Movie-Roulette/pkgs/container/movie-roulette)
[![GitHub Sponsor](https://img.shields.io/github/sponsors/sahara101?label=Sponsor&logo=GitHub)](https://github.com/sponsors/sahara101)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-Support%20Development-yellow?logo=ko-fi)](https://ko-fi.com/sahara101/donate)

Movie Roulette has two themes, **Cinema** and **Modern (HeroUI)**. Choose one in **Settings → Features → Display → Theme**. Each account keeps its own choice on every device. With sign-in off, each browser does. The [Cinema guide](CINEMA.md) explains every page, the shortcuts and the iPhone Duo layouts.

See it in action in the [v6.0.0 trailer](https://github.com/sahara101/Movie-Roulette/releases/tag/v6.0.0).

## Cinema
<div align="center">
  <a href=".github/screenshots/cinema-discover.jpg">
    <img src=".github/screenshots/cinema-discover.jpg" width="800" alt="Discover page in the Cinema theme">
  </a>
</div>

<table>
  <tr>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-library.jpg"><img src=".github/screenshots/cinema-library.jpg" alt="Library"></a><br>Library</td>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-collections.jpg"><img src=".github/screenshots/cinema-collections.jpg" alt="Collections"></a><br>Collections</td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-now-watching.jpg"><img src=".github/screenshots/cinema-now-watching.jpg" alt="Now Watching card"></a><br>Now Watching card</td>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-share.jpg"><img src=".github/screenshots/cinema-share.jpg" alt="Share what you are watching"></a><br>Share what you are watching</td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-random-grid.jpg"><img src=".github/screenshots/cinema-random-grid.jpg" alt="Random grid"></a><br>Random grid</td>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-requests.jpg"><img src=".github/screenshots/cinema-requests.jpg" alt="Movie requests"></a><br>Movie requests</td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-collection.jpg"><img src=".github/screenshots/cinema-collection.jpg" alt="Collection warning"></a><br>Collection warning</td>
    <td width="50%" align="center"><a href=".github/screenshots/cinema-settings.jpg"><img src=".github/screenshots/cinema-settings.jpg" alt="Theme and backdrop settings"></a><br>Theme and backdrop settings</td>
  </tr>
</table>

### Phones and iPhone Duo
<div align="center">
  <a href=".github/screenshots/cinema-phone.jpg"><img src=".github/screenshots/cinema-phone.jpg" height="420" alt="Cinema on a phone"></a>
  <a href=".github/screenshots/cinema-duo-book.jpg"><img src=".github/screenshots/cinema-duo-book.jpg" height="420" alt="Cinema on iPhone Duo, folded like a book"></a>
</div>

- [iPhone Duo folded like a laptop](.github/screenshots/cinema-duo-tabletop.jpg)
- [Login page](.github/screenshots/cinema-login.jpg)

## Modern (HeroUI)
<div align="center">
  <a href=".github/screenshots/modern-discover.jpg">
    <img src=".github/screenshots/modern-discover.jpg" width="800" alt="Main page in the Modern theme">
  </a>
</div>

- [Collections Page](.github/screenshots/collections-page-new.png)
- [Collections Page Details](.github/screenshots/collections-page-details-new.png)
- [Collections View](.github/screenshots/collections-view-new.png)
- [Cast & Crew Details](.github/screenshots/cast-example-new.png)
- [Movie Details](.github/screenshots/movie-details-example-new.png)
- [Filmography View](.github/screenshots/filmography-example-new.png)
- [PWA on Mobile](.github/screenshots/pwa-interface-mobile-new.png)
- [Login Page](.github/screenshots/login-page-new.png)
- [Homepage widget](.github/screenshots/homepage-modern.png)

## Cinema Poster Mode
- [Poster display](.github/screenshots/poster-mode.png)

## Upgrading to v6.0.0

- Cinema is the theme until someone chooses one. To keep Modern as the default for everyone, set `CINEMA_MODE=FALSE`.
- The plain layout and `USE_HEROUI_THEME` are gone. The old variable is ignored.
- Back up your data folder first. Saved movies and recent requests are stored there in two new files.

## Star History

<a href="https://www.star-history.com/?type=date&repos=sahara101%2FMovie-Roulette">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=sahara101/Movie-Roulette&type=date&theme=dark&legend=top-left&sealed_token=ja7Sc7IiLCcYfH6PCwCSxPZAU7AQDcFdabQr6i0XqAPpd1YJm7GBlX7WNInIgg2qEKRQMFZeA6AzTOTQ4sDFNYqLFv7R_zYFQLBhuc5vP7zfxqYBQTTbL23Uyjcfd5jGIL9K6f-htJ04g5C_WIzT73aa5bfCsgRY4u_5RLZc_YZ9YfjDKLd1wMBaFI8Q" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=sahara101/Movie-Roulette&type=date&legend=top-left&sealed_token=ja7Sc7IiLCcYfH6PCwCSxPZAU7AQDcFdabQr6i0XqAPpd1YJm7GBlX7WNInIgg2qEKRQMFZeA6AzTOTQ4sDFNYqLFv7R_zYFQLBhuc5vP7zfxqYBQTTbL23Uyjcfd5jGIL9K6f-htJ04g5C_WIzT73aa5bfCsgRY4u_5RLZc_YZ9YfjDKLd1wMBaFI8Q" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=sahara101/Movie-Roulette&type=date&legend=top-left&sealed_token=ja7Sc7IiLCcYfH6PCwCSxPZAU7AQDcFdabQr6i0XqAPpd1YJm7GBlX7WNInIgg2qEKRQMFZeA6AzTOTQ4sDFNYqLFv7R_zYFQLBhuc5vP7zfxqYBQTTbL23Uyjcfd5jGIL9K6f-htJ04g5C_WIzT73aa5bfCsgRY4u_5RLZc_YZ9YfjDKLd1wMBaFI8Q" />
 </picture>
</a>

## Contributing

This project was extended with the assistance of AI tools. The core functionality is based on [Random-Plex-Movie](https://github.com/Akasiek/Random-Plex-Movie) and has been expanded with additional features and integrations.

## Features

-  **Media Server Support**: Get random movies with Plex, Jellyfin, Emby
-  **Two Themes**: Cinema with full-screen artwork, or Modern (HeroUI) with glass cards
-  **Library**: Browse, search and filter your movies, and save a shortlist
-  **Random Grid**: Get a whole screen of random picks at once
-  **Now Watching**: See your progress on the main page and share it as a picture
-  **Cinema Poster Mode**: Digital movie poster display with real-time progress
-  **Collections Page**: Find all collections with missing watched movies. Optionally connect Trakt, Simkl or Watchlo to include watch history
-  **Smart Discovery**: Filter by watch status, genre, year, rating, and the time a movie should finish
-  **Watch Together** (Plex): Choose who is joining you and pick a movie nobody in the group has seen, or one on everyone's Plex watchlist
-  **PWA Support**: Install as app on mobile and desktop, with layouts that follow the fold on iPhone Duo
-  **Device Control**: Power on Apple TV and TV devices directly in the selected service application
-  **Service Integration**: 
  - Trakt, Simkl or Watchlo for global watch status (one active provider per user)
  - Seerr or Ombi for requests
  - YouTube for trailers
- **Authentication System**: Login with Media Servers, local admin (pass/passkey), Plex Managed User.
 
> **Note**: Ensure your client devices and Plex server are on the same network. On the first run, a Plex cache file will be created to enhance movie loading speeds.
 
## Tested Players
### Plex
- Apple TV - with turn on function and app start
- Plex HTPC MacOS Client
- iPhone
- Plex for LGTV (WebOS) - with turn on function and app start
- Xiaomi MI TV Box S (Android)
### Jellyfin
- All cast capable devices
- Apple TV - with turn on function and app start
- Jellyfin for LGTV (WebOS) - with turn on function and app start
### Emby
- All cast capable devices
- Apple TV - with turn on function and app start
- Emby for LGTV (WebOS) - with turn on function and app start

## Quick Start

## Container Images

| Registry | Architecture | Image Path |
|----------|--------------|------------|
| Docker Hub | AMD64 + ARM64 + ARMv7 | `sahara101/movie-roulette:latest` |
| Docker Hub | ARM64/ARMv7 (legacy) | `sahara101/movie-roulette:arm-latest` |
| GHCR | AMD64 + ARM64 + ARMv7 | `ghcr.io/sahara101/movie-roulette:latest` |
| GHCR | ARM64/ARMv7 (legacy) | `ghcr.io/sahara101/movie-roulette:arm-latest` |

`latest` is a multi-arch manifest — Docker and Kubernetes will automatically pull the correct image for your node's architecture. Instead of `latest` you can also use the version number (e.g. `v6.0.0`).

```yaml
services:
  movie-roulette:
    image: #See above
    container_name: movie-roulette
    ports:
      - "4000:4000"
    volumes:
      - ./movie_roulette_data:/app/data
    restart: unless-stopped
```

Visit `http://your-server:4000` and configure your services.

> **Note**: For device control (Apple TV/LG TV), use `network_mode: host` instead of port mapping.

## Native Clients

For MacOS non-docker application please check [here](https://github.com/sahara101/Movie-Roulette/tree/macOS)

## First Run

1. Automatically redirects to settings if no services are configured
2. Set up at least one media server (Plex/Jellyfin/Emby)
3. Optional: Enable Auth
4. Automatic redirection to admin user setup page
5. Wait for initial cache building for Plex
6. Optional: Configure watch tracking (Trakt, Simkl or Watchlo) and a request service (Seerr or Ombi)

## Key Configuration

### Media Servers

#### Plex
- Server URL
- Token (OAuth available)
- Movie Libraries (auto-scan available)

#### Jellyfin
- Server URL
- API Key
- User ID

#### Emby
- Server URL
- API Key
- User ID

### Integrations
- TMDb (built-in key provided or custom API)
- Trakt or Simkl (built-in apps with optional custom credentials), or Watchlo (API token)
- Seerr or Ombi (optional, for requests)

### Devices
- Apple TV (auto-discovery available, or enter its IP address)
- LG WebOS, Samsung Tizen (pre-alpha), Android Sony (pre-alpha) (network scanning available)

See [sample-compose.yml](sample-compose.yml) for full configuration options.

## Features in Action

1. **Standard Mode**
   - Random movie selection
   - Filter options
   - Search movies
   - Movie details and trailers
   - Cast/crew filmographies

2. **Cinema Poster Mode**
   - Real-time playback status
   - Now Playing display
   - Screensaver Mode
   - Custom default text in Default Poster Mode
   - Multiple user monitoring

3. **Homepage Mode**
   - Embed the home page as a read-only movie card in [Homepage](https://gethomepage.dev/).
   - The widget always uses Modern (HeroUI) and loads a movie automatically, even if the full app uses Cinema or waits for a click. Turn Homepage Mode off in `/settings#features` to return to the saved theme.

4. **Collections Page**
   - Request individual movies which are missing from library
   - Request movies in bulk in each collection
   - Availabe buttons/status:
      - Watch and Watch Again
      - Request
      - Requested
      - Watched on the selected tracking provider
   - Integration with Trakt, Simkl or Watchlo for a full list of collections
   - Search and display a random collection 

5. **Library** (`/library`)
   - Browse, search, filter and sort the whole library
   - Save movies for later and shuffle within the current results
   - Random grid at `/grid_view`

6. **Requests** (`/requests`)
   - Search TMDb and see what is already in your library
   - Request missing movies through Seerr or Ombi
   - Revisit your recent requests

## Setup

### UI vs ENV Configuration

Movie Roulette offers two ways to configure the application:

1. **Settings UI** (Recommended)
   - Easy-to-use interface at `/settings`
   - Auto-discovery features
   - Real-time validation
   - Visual configuration

2. **Environment Variables**
   - Override UI settings
   - Lock settings in UI

> ⚠️ **Important**: When a setting is configured through ENV variables, it will:
> - Take precedence over UI settings
> - Show as "Set by environment variable" in UI
> - Be locked/disabled in settings interface

### Environment Variables

### Required (if using service)
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `PLEX_URL` | Plex server URL | - | ✅ Settings with test |
| `PLEX_TOKEN` | Plex auth token | - | ✅ OAuth flow |
| `PLEX_MOVIE_LIBRARIES` | Movie library names | "Movies" | ✅ Library scanner |
| `JELLYFIN_URL` | Jellyfin server URL | - | ✅ Settings |
| `JELLYFIN_API_KEY` | Jellyfin API key | - | ✅ Auto setup |
| `JELLYFIN_USER_ID` | Jellyfin user ID | - | ✅ Auto setup |
| `EMBY_URL` | Emby server URL | - | ✅ Settings |
| `EMBY_API_KEY` | Emby API key | - | ✅ Settings |
| `EMBY_USER_ID` | Emby user ID | - | ✅ Settings |

### Optional, but highly recommended
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `FLASK_SECRET_KEY` | Securely sign the session cookie | Random on startup | - |
| `CORS_ALLOWED_ORIGINS` | Allowed WebSocket origins. Set to your domain when behind a reverse proxy (e.g. `https://yourdomain.com`) | `*` | - |

### Optional Features
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `AUTH_ENABLED` | Authentication | FALSE | ✅ Settings |
| `AUTH_SESSION_LIFETIME` | Auth session lifetime in s | 86400 | ✅ Settings |
| `AUTH_PASSKEY_ENABLED` | Passkey | FALSE | ✅ Settings |
| `AUTH_RELYING_PARTY_ID` | Domain Identifier for Passkeys | ✅ Settings |
| `AUTH_RELYING_PARTY_ORIGIN` | Full Base URL for Passkeys | ✅ Settings |
| `ENABLE_MOVIE_LOGOS` | Show TMDB title logos | FALSE | ✅ Settings (per account) |
| `LOAD_MOVIE_ON_START` | Directly show a movie or show a button | TRUE | ✅ Settings (per account) |
| `DISABLE_SETTINGS` | Lock Settings page | FALSE | - |
| `HOMEPAGE_MODE` | Read-only Modern (HeroUI) widget at `/` | FALSE | ✅ Settings |
| `TMDB_API_KEY` | Custom TMDb key | Built-in key | ✅ Settings |
| `USE_LINKS` | Show links buttons | TRUE | ✅ Settings |
| `USE_FILTER` | Show filter button | TRUE | ✅ Settings |
| `USE_WATCH_BUTTON` | Show Watch button | TRUE | ✅ Settings |
| `USE_NEXT_BUTTON` | Show next button | TRUE | ✅ Settings |
| `USE_GRID_VIEW` | Show grid view button on main page | true | ✅ Settings |
| `ENABLE_MOBILE_TRUNCATION` | Choose if descriptions are truncated on mobile | FALSE | ✅ Settings (per account) |
| `SHOW_NOW_WATCHING_CARD` | Show live Now Watching card on main page | TRUE | ✅ Settings (per account) |
| `SHOW_PICK_WHEEL` | Spin a wheel of posters before each pick (Cinema) | TRUE | ✅ Settings (per account) |
| `PICK_WHEEL_SOUND` | Tick as each poster passes the pointer (Cinema) | FALSE | ✅ Settings (per account) |
| `LOGIN_BACKDROP_ENABLED` | Show movie backdrops on the login page | TRUE | ✅ Settings |
| `CINEMA_MODE` | Theme until someone chooses one. Use `TRUE` for Cinema or `FALSE` for Modern (HeroUI). | TRUE | Settings → Features → Display → Theme |
| `PLEX_WATCH_TOGETHER` | Pick movies for a group: ones nobody has seen, or ones on everyone's watchlist (Plex only) | FALSE | ✅ Settings |

### Request Service (Optional)
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `SEERR_URL` | Seerr URL | - | ✅ Settings |
| `SEERR_API_KEY` | Seerr API key | - | ✅ Settings |
| `OMBI_URL` | Ombi server URL | - | ✅ Settings |
| `OMBI_API_KEY` | Ombi API key | - | ✅ Settings |
| `REQUEST_SERVICE_DEFAULT` | Default request service | "auto" | ✅ Settings |
| `REQUEST_SERVICE_PLEX` | Plex request service override | "auto" | ✅ Settings |
| `REQUEST_SERVICE_JELLYFIN` | Jellyfin request service override | "auto" | ✅ Settings |
| `REQUEST_SERVICE_EMBY` | Emby request service override | "auto" | ✅ Settings |

### Device Control (Optional)
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `APPLE_TV_ID` | Apple TV identifier | - | ✅ Auto-discovery |
| `APPLE_TV_ADDRESS` | Apple TV IP address, used together with `APPLE_TV_ID` when discovery does not find it | - | ✅ Settings |
| `TV_<NAME>_TYPE` | TV type (`webos`, `tizen`, `android`) | - | ✅ Auto-discovery |
| `TV_<NAME>_IP` | TV IP address | - | ✅ Auto-discovery |
| `TV_<NAME>_MAC` | TV MAC address | - | ✅ Auto-discovery |
> Note: Replace <NAME> with your chosen TV identifier (e.g., TV_LIVING_ROOM_TYPE: "webos"). Only use letters, numbers, and underscores.

### Cinema Poster (Optional)
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `TZ` | Poster timezone | UTC | ✅ Settings |
| `DEFAULT_POSTER_TEXT` | Default text | - | ✅ Settings |
| `PLEX_POSTER_USERS` | Plex users to monitor | - | ✅ User selector |
| `JELLYFIN_POSTER_USERS` | Jellyfin users to monitor | - | ✅ User selector |
| `EMBY_POSTER_USERS` | Emby users to monitor | - | ✅ User selector |
| `POSTER_MODE` | Type of poster to show when no movie playing | Default | ✅ Settings |
| `POSTER_DISPLAY_MODE` | When playing a movie, what to show first | first_active| ✅ Settings |
| `SCREENSAVER_INTERVAL` | How often to update the screensaver | 300 | ✅ Settings |
| `POSTER_CINEMA_OVERLAY` | Show director/tagline/cast overlay in screensaver | true | ✅ Settings |
| `PREFERRED_POSTER_USER` | Define an user that should always be visible | - | ✅ User selector |
| `PREFERRED_POSTER_SERVICE` | To which service te above user belongs to | - | ❌ Automatic |
> Note: `POSTER_MODE` options: `default` or `screensaver` ; 
> `POSTER_DISPLAY_MODE` options: `first_active` or `preferred_user`

### Custom Trakt (Optional)
| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `TRAKT_CLIENT_ID` | Custom Trakt app ID | Built-in app | ✅ Built-in auth |
| `TRAKT_CLIENT_SECRET` | Custom Trakt app secret, required whenever `TRAKT_CLIENT_ID` is set | Built-in app | ✅ Built-in auth |
| `TRAKT_ACCESS_TOKEN` | Custom access token | - | ✅ Built-in auth |
| `TRAKT_REFRESH_TOKEN` | Custom refresh token | - | ✅ Built-in auth |

### Watch Tracking (Optional)
Only one tracking provider is active for each user. Select **None**, **Trakt**, **Simkl**, or **Watchlo** under **Settings > Watch Tracking**. Connecting an account also makes it the active provider. Several accounts can stay connected at the same time, but only the selected one contributes watched status; the others are left untouched and no token is deleted, so switching back does not require reconnecting.

#### Trakt
Trakt connections use its Device Code flow. Movie Roulette includes a built-in Trakt application, so no configuration is needed: select **Trakt**, choose **Connect Trakt Account**, then open the displayed activation page and enter the short code. To use your own Trakt application instead, set both `TRAKT_CLIENT_ID` and `TRAKT_CLIENT_SECRET` (Trakt requires the secret for the device and refresh grants). The app polls Trakt securely from the server and synchronizes watched movies as soon as the connection succeeds.

Trakt access tokens are valid for seven days and are refreshed automatically. Each refresh returns a new refresh token that replaces the previous one, so Movie Roulette stores the rotated pair after every exchange. If Trakt rejects a stored session, the tokens are cleared and the UI asks for a new connection.

#### Simkl
Movie Roulette includes a Simkl application Client ID. Select **Simkl**, choose **Connect Simkl Account**, open the displayed authorization URL, and enter the PIN. Every authenticated Movie Roulette user connects their own Simkl account; accounts do not share watch history or access tokens.

The Simkl PIN flow does not use a client secret, redirect URI, or refresh token. Its long-lived access token remains available until it expires or access is revoked. Self-hosters who prefer their own Simkl application can override the built-in Client ID through `SIMKL_CLIENT_ID`.

Simkl synchronization stores completed TMDb movie IDs locally. Subsequent updates check Simkl activity timestamps first and only download changed history when necessary. The selected provider contributes watched status to movie filters, collection completion, ratings, and external links.

#### Watchlo
[Watchlo](https://watchlo.tv) connections use a personal API token. In Watchlo, open **Settings > API tokens** and create a token; **Read only** access is enough. Then select **Watchlo** in Movie Roulette, choose **Connect Watchlo Account**, and paste it. Each authenticated Movie Roulette user connects their own Watchlo account.

Movie Roulette only reads from Watchlo. Every synchronization compares the full movie history, so plays you remove in Watchlo disappear here too. Watchlo has no community score, so no tracker rating is shown. Opening a movie's Watchlo link looks up its page, and Watchlo adds the title to its catalog if it is missing. Changing your Watchlo password revokes the token; Movie Roulette then disconnects the account and you can paste a new one.

| Variable | Description | Default | UI Alternative |
|----------|-------------|---------|----------------|
| `TRACKING_PROVIDER` | Lock the instance to `none`, `trakt`, `simkl`, or `watchlo` | Per-user UI selection | ✅ Provider selector |
| `SIMKL_CLIENT_ID` | Override the built-in Movie Roulette Simkl application Client ID | Built-in app | ❌ Environment only |
| `SIMKL_ACCESS_TOKEN` | Global Simkl account access token | - | ✅ Per-user PIN authorization |
| `WATCHLO_API_TOKEN` | Global Watchlo API token | - | ✅ Per-user token |

Leave `TRACKING_PROVIDER` unset to allow each user to choose a provider. Each user can connect their own Simkl account through PIN authorization without configuring a Client ID, client secret, or redirect URI.

## Plex Configuration
### Plex Client

Navigate to settings and enable Advertise as Player.

Current versions of Plex for Apple TV no longer have this option. Pair the Apple TV in **Settings → Clients** instead. It then always appears as a player, even when it is off. Starting a movie can take up to a minute if the TV was off. Movies play under the Plex profile that is active on the TV.

### Plex Server

Go to settings → Network and activate Enable Local Network Discovery (GDM).

## Advanced Configuration

### Apple TV Setup with ENV
Pairing in **Settings → Clients** is easier and needs no commands. Use these steps only if you configure the Apple TV with environment variables.

1. Get Apple TV ID:
   ```
   docker exec -ti movie-roulette /bin/sh
   atvremote scan
   ```

2. Note the Apple TV Identifier (format: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx)
3. Add to environment:
  environment:
  APPLE_TV_ID: "your-apple-tv-identifier"

4. Pair with Apple TV:
   ```
   docker exec -ti movie-roulette /bin/sh
   atvremote --storage-filename /app/data/pyatv.conf --id YOUR-ID --protocol companion pair
   ```
5. Enter PIN shown on Apple TV

### TV Device Setup
Movie Roulette supports multiple TV instances using a dynamic naming pattern. Each TV is configured with a name and its required parameters. The application supports multiple TV platforms:

Supported TV Types:
- `webos`: LG WebOS TVs
- `tizen`: Samsung Tizen TVs
- `android`: Android-based TVs

Configuration example:
```yaml
environment:
  # Example for LG WebOS TV in living room
  TV_LIVING_ROOM_TYPE: "webos"
  TV_LIVING_ROOM_IP: "192.168.1.100"
  TV_LIVING_ROOM_MAC: "AA:BB:CC:DD:EE:FF"
  
  # Example for Samsung TV in bedroom
  TV_BEDROOM_TYPE: "tizen"
  TV_BEDROOM_IP: "192.168.1.101"
  TV_BEDROOM_MAC: "11:22:33:44:55:66"
  
  # Example for Android TV in kitchen
  TV_KITCHEN_TYPE: "android"
  TV_KITCHEN_IP: "192.168.1.102"
  TV_KITCHEN_MAC: "CC:DD:EE:FF:00:11"
```

### Homepage Integration
Add to <a href="http://gethomepage.dev" target="_blank" rel="noopener noreferrer">Homepage</a>'s services.yaml:
```
- Movie Roulette:
    - Movie Roulette:
        icon: /images/icons/movie-roulette.png
        widget:
          type: iframe
          src: "http://your-server:4000"
          classes: h-96 w-full
          referrerPolicy: same-origin
```

## Troubleshooting

### Plex
Issue: Pressing the "WATCH" button doesn’t show any client.

- Verify Advertise as Player is enabled on the Plex client and restart the app.
- Check for active clients using:
```curl -X GET "http://PLEXIP:32400/clients?X-Plex-Token=PLEXTOKEN"```
- (Apple TV) Disable and re-enable Advertise as Player, force close the app, and restart. If your version doesn’t have this option, pair the Apple TV in **Settings → Clients**.
  
Issue: Apple TV isn’t found.

- Wake the Apple TV and search again.
- Automatic search needs `network_mode: host`. Without it, enter the IP address from the TV’s **Settings → Network**.

Issue: Apple TV doesn’t turn on.

- Pair it again in **Settings → Clients**. The pairing is saved in `/app/data`, so mount that folder to keep it when the container is recreated.
  
Issue: Browser doesn’t load the poster or background.

- Use the FQDN (Fully Qualified Domain Name) for Plex/Jellyfin in the environment variables/settings instead of the IP address.

## Support

If you find Movie Roulette useful, consider supporting development:

[![GitHub Sponsor](https://img.shields.io/github/sponsors/sahara101?label=Sponsor&logo=GitHub)](https://github.com/sponsors/sahara101)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-Support%20Development-yellow?logo=ko-fi)](https://ko-fi.com/sahara101/donate)

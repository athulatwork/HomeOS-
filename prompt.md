# Project: HomeOS – MCP Server Development

Act as a senior Python developer and mentor. Help me develop an MCP (Model Context Protocol) server for my existing HomeOS project.

## 1. Project Vision

HomeOS is an AI-powered personal home assistant.

My long-term goal is to control my TCL Android TV using natural-language and voice commands from my Android phone.

Example:

"Play the latest video from M4Tech on my TV."

However, development is divided into two phases.

**Phase 1: Ubuntu → TV**
- Ubuntu laptop hosts HomeOS.
- HomeOS communicates with TCL Android TV through ADB over Wi-Fi.
- MCP exposes TV capabilities as tools.
- An AI agent will eventually interpret natural-language commands.

**Phase 2: Mobile → Ubuntu → TV**
- Build a Flutter mobile application.
- Connect the mobile app to Ubuntu through a secure backend API.
- Add voice recognition and remote control.
- Reuse the existing HomeOS controllers and MCP capabilities.

Do not implement Phase 2 yet.

## 2. Existing Technology

- Ubuntu 24.04
- Python 3.12
- MCP Python SDK 2.3.0
- TCL Android TV
- ADB over Wi-Fi
- YouTube Android TV application

TV ADB connection:

`10.133.235.184`

YouTube package:

`com.google.android.youtube.tv`

Virtual environment:

`.venv`

## 3. Existing Project Structure

```text
homeos_starter/
├── main.py
├── homeos/
│   ├── __init__.py
│   ├── adb.py
│   ├── tv.py
│   ├── youtube.py
│   └── cli.py
├── README.md
└── .gitignore
```

Preserve this architecture. Do not rewrite the entire project.

## 4. Existing Components

### ADBClient – homeos/adb.py

Responsibilities:
- Execute ADB commands.
- Execute Android shell commands.
- Handle the selected device ID.
- Handle subprocess errors and timeouts.

### TVRemote – homeos/tv.py

Responsibilities:
- D-pad navigation.
- Select and back.
- Home.
- Volume up/down.
- Mute.
- Play/pause.
- Set volume.
- Get volume.

It receives ADBClient through its constructor.

### YouTubeController – homeos/youtube.py

Responsibilities:
- Open YouTube.
- Search videos.
- Play/pause.
- Next/previous video.
- Forward 10 seconds.
- Rewind 10 seconds.

It also receives ADBClient through its constructor.

## 5. MCP Server Requirements

Create:

`homeos/mcp_server.py`

Use the installed MCP SDK 2.3.0.

The actual installed API has been inspected.

MCPServer constructor:

```python
MCPServer(
    name=None,
    title=None,
    description=None,
    instructions=None,
    ...
)
```

Important methods:

```python
server.add_tool(...)
server.tool(...)
server.resource(...)
server.run(transport="stdio")
```

Do not assume the API of older MCP SDK versions.

If additional API details are needed, inspect the installed SDK and its documentation before implementing.

Initially use STDIO transport because the server will run locally on Ubuntu.

## 6. MCP Tools to Implement

### TV tools

1. `tv_get_volume`
   - Return current volume, minimum, maximum and mute status.

2. `tv_set_volume`
   - Accept an integer between 0 and 100.
   - Validate the input.
   - Set the TV volume.

3. `tv_volume_up`

4. `tv_volume_down`

5. `tv_mute`

6. `tv_press_button`
   - Accept only approved buttons.
   - Never accept arbitrary ADB commands.

7. `tv_go_home`

8. `tv_go_back`

### YouTube tools

1. `youtube_open`
2. `youtube_search`
3. `youtube_play_pause`
4. `youtube_next_video`
5. `youtube_previous_video`
6. `youtube_forward_10_seconds`
7. `youtube_rewind_10_seconds`

Every MCP tool must have:
- A clear name.
- A meaningful description.
- Appropriate input validation.
- Useful return values.
- Error handling.

## 7. Architecture

Keep the architecture simple.

```text
                HomeOS MCP Server
                        |
              +---------+---------+
              |                   |
         TVRemote          YouTubeController
              |                   |
              +---------+---------+
                        |
                    ADBClient
                        |
                  Android TV
```

The MCP server must reuse existing controllers.

Do not put ADB implementation inside the MCP server.

Do not duplicate TV

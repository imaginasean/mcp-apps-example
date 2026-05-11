---
name: add-app-to-server-2
description: This skill should be used when the user asks to "add an app to my MCP server", "add UI to my MCP server", "add a view to my MCP tool", "enrich MCP tools with UI", "add interactive UI to existing server", or "add MCP Apps to my server". Works for both TypeScript and Python (FastMCP) servers. Builds the UI as a self-contained HTML resource (vite + vite-plugin-singlefile) so it loads inside the host's sandboxed iframe under a strict CSP, then wires it to a tool via `_meta.ui.resourceUri`. Includes a live verification step that confirms the protocol wiring with an MCP client.
---

# Add UI to MCP Server (v2)

Enrich an existing MCP server's tools with interactive UIs using the MCP Apps SDK (`@modelcontextprotocol/ext-apps`).

## How It Works

Existing tools get paired with HTML resources that render inline in the host's conversation. The tool continues to work for text-only clients — UI is an enhancement, not a replacement. Each tool that benefits from UI gets linked to a resource via `_meta.ui.resourceUri`, and the host renders that resource in a sandboxed iframe when the tool is called.

## Critical: bundle the UI, do not import the SDK from a CDN

The host renders the resource in a sandboxed iframe with a **strict CSP** (typically no `unsafe-eval`, no external `script-src`, no external `connect-src`). Loading the SDK at runtime from `https://esm.sh` (or any other CDN) will be blocked even when the resource declares `connectDomains` / `resourceDomains` — those declarations are advisory and the host MAY apply a stricter base CSP. When the script fails to load, the iframe simply renders the static HTML shell with no JS, which looks like "the chrome shows but the chart/table is empty".

Always ship the UI as a single self-contained HTML file produced by `vite` + `vite-plugin-singlefile`, with the SDK and your app code inlined.

## Getting Reference Code

Clone the SDK repository for working examples and API documentation:

```bash
git clone --branch "v$(npm view @modelcontextprotocol/ext-apps version)" --depth 1 https://github.com/modelcontextprotocol/ext-apps.git /tmp/mcp-ext-apps
```

### API Reference (Source Files)

Read JSDoc documentation directly from `/tmp/mcp-ext-apps/src/`:

| File                         | Contents                                                                                               |
| ---------------------------- | ------------------------------------------------------------------------------------------------------ |
| `src/app.ts`                 | `App` class, handlers (`ontoolinput`, `ontoolresult`, `onhostcontextchanged`, `onteardown`), lifecycle |
| `src/server/index.ts`        | `registerAppTool`, `registerAppResource`, `getUiCapability`, tool visibility options                   |
| `src/spec.types.ts`          | All type definitions: `McpUiHostContext`, CSS variable keys, display modes                             |
| `src/styles.ts`              | `applyDocumentTheme`, `applyHostStyleVariables`, `applyHostFonts`                                      |
| `src/react/useApp.tsx`       | `useApp` hook for React apps                                                                           |
| `src/react/useHostStyles.ts` | `useHostStyles`, `useHostStyleVariables`, `useHostFonts` hooks                                         |

### Key Examples (Mixed Tool Patterns)

These examples demonstrate servers with both App-enhanced and plain tools — the exact pattern you're adding:

| Example                           | Pattern                                                                                |
| --------------------------------- | -------------------------------------------------------------------------------------- |
| `examples/map-server/`            | `show-map` (App tool) + `geocode` (plain tool)                                         |
| `examples/pdf-server/`            | `display_pdf` (App tool) + `list_pdfs` (plain tool) + `read_pdf_bytes` (app-only tool) |
| `examples/system-monitor-server/` | `get-system-info` (App tool) + `poll-system-stats` (app-only polling tool)             |

### Framework Templates

Learn and adapt from `/tmp/mcp-ext-apps/examples/basic-server-{framework}/`:

| Template                  | Key Files                                           |
| ------------------------- | --------------------------------------------------- |
| `basic-server-vanillajs/` | `server.ts`, `src/mcp-app.ts`, `mcp-app.html`       |
| `basic-server-react/`     | `server.ts`, `src/mcp-app.tsx` (uses `useApp` hook) |
| `basic-server-vue/`       | `server.ts`, `src/App.vue`                          |
| `basic-server-svelte/`    | `server.ts`, `src/App.svelte`                       |
| `basic-server-preact/`    | `server.ts`, `src/mcp-app.tsx`                      |
| `basic-server-solid/`     | `server.ts`, `src/mcp-app.tsx`                      |

## Step 1: Analyze Existing Tools

Before writing any code, analyze the server's existing tools and determine which ones benefit from UI.

1. Read the server source and list all registered tools.
2. For each tool, assess whether it would benefit from UI (returns data that could be visualized, involves user interaction, etc.) vs. is fine as text-only (simple lookups, utility functions).
3. Identify tools that could become **app-only helpers** (data the UI needs to poll/fetch but the model doesn't need to call directly).
4. Present the analysis to the user and confirm which tools to enhance.

### Decision Framework

| Tool output type                 | UI benefit                                  | Example                           |
| -------------------------------- | ------------------------------------------- | --------------------------------- |
| Structured data / lists / tables | High — interactive table, search, filtering | List of items, search results     |
| Metrics / numbers over time      | High — charts, gauges, dashboards           | System stats, analytics, weather  |
| Media / rich content             | High — viewer, player, renderer             | Maps, PDFs, images, video         |
| Simple text / confirmations      | Low — text is fine                          | "File created", "Setting updated" |
| Data for other tools             | Consider app-only                           | Polling endpoints, chunk loaders  |

## Step 2: Stand Up a UI Build Pipeline (per-server pattern)

The UI is always a Node project regardless of what language the server is written in. Keep it in a sibling folder so it does not pollute the server source tree.

### Layout

```
my-server/
├── (server source — TS, Python, etc.)
└── web/
    ├── package.json
    ├── vite.config.js
    ├── forecast-daily.html        # one entry per distinct UI
    └── src/
        ├── main.js
        └── styles.css
```

### Dependencies

Run inside `web/`:

```bash
npm install @modelcontextprotocol/ext-apps vite vite-plugin-singlefile
```

For framework UIs add `react react-dom @vitejs/plugin-react`, `vue @vitejs/plugin-vue`, etc.

Use `npm install` to add dependencies — never specify version numbers from memory.

### Vite configuration (`web/vite.config.js`)

```js
import { defineConfig } from 'vite'
import { viteSingleFile } from 'vite-plugin-singlefile'

export default defineConfig({
  plugins: [viteSingleFile()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rollupOptions: {
      input: 'forecast-daily.html', // one input per distinct UI
    },
  },
})
```

### Build script (`web/package.json`)

```json
{
  "name": "my-server-web",
  "private": true,
  "type": "module",
  "scripts": {
    "build": "vite build"
  }
}
```

The server-side step that registers the resource MUST read the **built** file under `web/dist/` — never the source HTML. Document `npm install && npm run build` in `web/` as a prerequisite to running the server.

### HTML entry (`web/forecast-daily.html`)

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Forecast</title>
    <link rel="stylesheet" href="/src/styles.css" />
  </head>
  <body>
    <main id="root"></main>
    <script type="module" src="/src/main.js"></script>
  </body>
</html>
```

## Step 3: Write the App Entry (`web/src/main.js`)

Register **all** handlers BEFORE `app.connect()` so you do not miss the first `ui/notifications/tool-result` the host delivers right after the init handshake. Read tool data from `params.structuredContent` first; fall back to parsing the JSON `text` content for hosts that did not forward structured content.

```js
import {
  App,
  PostMessageTransport,
  applyDocumentTheme,
  applyHostStyleVariables,
  applyHostFonts,
} from '@modelcontextprotocol/ext-apps'

function dataFromResult(params) {
  const sc = params?.structuredContent
  if (sc && typeof sc === 'object') return sc
  const text = params?.content?.find((b) => b.type === 'text')?.text
  if (typeof text === 'string') {
    try { return JSON.parse(text) } catch {}
  }
  return null
}

function render(data) { /* update DOM with data */ }

const app = new App({ name: 'My App', version: '1.0.0' }, {})

app.ontoolinput = () => render(null)              // optimistic clear
app.ontoolresult = (params) => render(dataFromResult(params))

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) applyDocumentTheme(ctx.theme)
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables)
  if (ctx.styles?.css?.fonts) applyHostFonts(ctx.styles.css.fonts)
  if (ctx.safeAreaInsets) {
    const { top, right, bottom, left } = ctx.safeAreaInsets
    document.body.style.padding = `${top}px ${right}px ${bottom}px ${left}px`
  }
}

render(null)
await app.connect(new PostMessageTransport(window.parent, window.parent))
```

Style with host CSS variables (`var(--color-background-primary)`, `var(--font-sans)`, `var(--border-radius-md)`, …) so the UI follows the host theme. See `src/spec.types.ts` for the full key list.

## Step 4: Wire the Tool to the UI Resource

The tool MUST keep its plain-text `content` so non-UI hosts still get a useful answer. Add `structuredContent` for the UI and `_meta.ui.resourceUri` linking the tool to the HTML resource. Use the same URI on both sides.

### TypeScript / Node servers

```ts
import {
  registerAppTool,
  registerAppResource,
  RESOURCE_MIME_TYPE,
} from '@modelcontextprotocol/ext-apps/server'
import fs from 'node:fs/promises'
import path from 'node:path'

const RESOURCE_URI = 'ui://my-server/forecast-daily.html'

registerAppTool(
  server,
  'get_forecast_daily',
  {
    description: 'Daily high/low forecast.',
    inputSchema: { city_state: z.string().optional() /* ... */ },
    _meta: { ui: { resourceUri: RESOURCE_URI } },
  },
  async (args) => {
    const data = await fetchDaily(args)
    return {
      content: [{ type: 'text', text: JSON.stringify(data) }], // text fallback
      structuredContent: { forecast: data, units: 'F' },        // for the UI
    }
  },
)

registerAppResource(
  server,
  'Forecast Chart',
  RESOURCE_URI,
  {
    description: 'Self-contained MCP App for the daily forecast.',
  },
  async () => ({
    contents: [
      {
        uri: RESOURCE_URI,
        mimeType: RESOURCE_MIME_TYPE,
        text: await fs.readFile(
          path.resolve(import.meta.dirname, 'web', 'dist', 'forecast-daily.html'),
          'utf-8',
        ),
      },
    ],
  }),
)
```

### Python / FastMCP servers

FastMCP exposes `_meta` via the `meta=` keyword on `@mcp.tool` and `@mcp.resource`. Return `ToolResult(content=..., structured_content=...)` to provide both the text fallback and structured data.

```python
from pathlib import Path
from fastmcp import FastMCP
from fastmcp.tools.tool import ToolResult

mcp = FastMCP("My Server")

RESOURCE_URI = "ui://my-server/forecast-daily.html"
APP_MIME = "text/html;profile=mcp-app"
BUNDLE = Path(__file__).resolve().parents[2] / "web" / "dist" / "forecast-daily.html"

@mcp.resource(
    RESOURCE_URI,
    name="Forecast Chart",
    description="Self-contained MCP App for the daily forecast.",
    mime_type=APP_MIME,
)
def forecast_app() -> str:
    if not BUNDLE.is_file():
        raise FileNotFoundError(
            f"Run `npm install && npm run build` in web/ — missing {BUNDLE}"
        )
    return BUNDLE.read_text(encoding="utf-8")

@mcp.tool(
    meta={
        "ui": {"resourceUri": RESOURCE_URI},
        "ui/resourceUri": RESOURCE_URI,  # legacy key, harmless extra
    }
)
def get_forecast_daily(city_state: str | None = None) -> ToolResult:
    data = fetch_daily(city_state)  # your existing logic
    return ToolResult(
        content=json.dumps(data, indent=2),
        structured_content={"forecast": data, "units": "F"},
    )
```

The MCP App MIME type is `text/html;profile=mcp-app`. Use that exact string when registering the resource manually; the TypeScript SDK exports it as `RESOURCE_MIME_TYPE`.

## Step 5: Verify the Wiring with an MCP Client

After the server is running, confirm the protocol surface end-to-end before pinging the host UI. Catching wiring issues here is much faster than debugging a blank iframe.

### Python (FastMCP client)

```python
import asyncio, json
from fastmcp import Client

async def main():
    async with Client("http://127.0.0.1:9595/mcp") as client:
        tool = next(t for t in await client.list_tools() if t.name == "get_forecast_daily")
        assert tool.meta["ui"]["resourceUri"] == "ui://my-server/forecast-daily.html"

        resources = await client.list_resources()
        ui = [r for r in resources if str(r.uri) == "ui://my-server/forecast-daily.html"]
        assert ui and ui[0].mimeType == "text/html;profile=mcp-app"

        html = (await client.read_resource(ui[0].uri))[0].text
        assert "esm.sh" not in html                            # no CDN imports
        assert "ui/notifications/tool-result" in html          # SDK is bundled

        result = await client.call_tool("get_forecast_daily", {"city_state": "Dublin, OH"})
        print(json.dumps(result.structured_content, indent=2)[:200])

asyncio.run(main())
```

### TypeScript (`@modelcontextprotocol/sdk` client)

Use `client.listTools()`, `client.listResources()`, `client.readResource(uri)`, and `client.callTool(...)` to assert the same four properties: tool meta, resource MIME, no `esm.sh` in HTML, and `structuredContent` on the call.

If any check fails, fix it now:

| Symptom                                                       | Likely cause                                                                       |
| ------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `tool.meta.ui` is missing                                     | Tool decorated without `_meta` / `meta=`                                           |
| Resource not in `resources/list`                              | Resource registered but server not restarted, or URI mismatch                      |
| Resource MIME is `text/html`                                   | Forgot the `;profile=mcp-app` suffix                                               |
| HTML contains `esm.sh` / `cdn.skypack` / etc.                 | UI is loading the SDK at runtime — re-bundle with `vite-plugin-singlefile`         |
| `structuredContent` empty                                     | Tool only returned `content` — also return `structured_content` / `structuredContent` |

## Optional Enhancements

### App-Only Helper Tools

Tools the UI calls but the model does not need to invoke directly (polling, pagination, chunk loading):

```ts
registerAppTool(
  server,
  'poll-data',
  {
    description: 'Polls latest data for the UI',
    _meta: { ui: { resourceUri: RESOURCE_URI, visibility: ['app'] } },
  },
  async () => {
    const data = await getLatestData()
    return { content: [{ type: 'text', text: JSON.stringify(data) }] }
  },
)
```

The UI calls these via `app.callServerTool('poll-data', {})`.

### CSP Configuration (when bundling is not enough)

If the UI legitimately needs external network access (a third-party API, a font provider that cannot be inlined, etc.), declare it on the resource. These declarations advise the host but do not relax bundle requirements for the SDK itself.

```ts
registerAppResource(server, 'My View', RESOURCE_URI, {
  _meta: {
    ui: {
      csp: {
        connectDomains: ['api.example.com'],
        resourceDomains: ['cdn.example.com'],
        frameDomains: ['embed.example.com'],
      },
    },
  },
}, readCallback)
```

For Python/FastMCP, pass the same shape via `meta={"ui": {"csp": {...}}}` on `@mcp.resource`.

### Streaming Partial Input

```ts
app.ontoolinputpartial = (params) => render(params.arguments)  // healed partial JSON
app.ontoolinput = (params) => render(params.arguments)         // final full input
```

### Graceful Degradation with `getUiCapability()`

Conditionally register the App tool only when the client supports the `text/html;profile=mcp-app` MIME type, falling back to a plain tool otherwise. See `getUiCapability` in `src/server/index.ts`.

### Fullscreen Mode

```ts
app.onhostcontextchanged = (ctx) => {
  if (ctx.availableDisplayModes?.includes('fullscreen')) showFullscreenButton()
  if (ctx.displayMode) container.classList.toggle('fullscreen', ctx.displayMode === 'fullscreen')
}

async function toggle() {
  const next = current === 'fullscreen' ? 'inline' : 'fullscreen'
  current = (await app.requestDisplayMode({ mode: next })).mode
}
```

## Common Mistakes to Avoid

1. **Loading the SDK from a CDN at runtime** — host CSP blocks `import ... from "https://esm.sh/..."`. The iframe renders the static shell with no JS and the user sees a blank widget. **Always bundle.**
2. **Reading the source HTML instead of the build output** — register the resource with `web/dist/<name>.html`, not `web/<name>.html`.
3. **Registering handlers after `connect()`** — the first `ui/notifications/tool-result` arrives during the init handshake; missing it leaves the UI empty even though structured content was sent.
4. **Forgetting the text `content` fallback** — text-only hosts (and the model itself) still need a usable answer.
5. **Wrong resource MIME type** — must be exactly `text/html;profile=mcp-app`. Plain `text/html` is treated as a generic resource and will not render as a view.
6. **Hardcoding colors and fonts** — use host CSS variables (`var(--color-*)`, `var(--font-*)`, `var(--border-radius-*)`) so the App matches the host theme.
7. **Ignoring safe area insets** — apply `ctx.safeAreaInsets` from `onhostcontextchanged` so the UI is not clipped on mobile hosts.
8. **Skipping rebuild after editing the UI** — the server reads `web/dist/<name>.html`; restart it after `npm run build` so the new bundle is served (resources are cached per process).

## Testing

### Using basic-host

```bash
# Terminal 1: build the UI, then run the server
( cd web && npm install && npm run build )
# Start your server (e.g. `tsx server.ts`, or `python server.py`)

# Terminal 2: run basic-host (from cloned repo)
cd /tmp/mcp-ext-apps/examples/basic-host
npm install
SERVERS='["http://localhost:3001/mcp"]' npm run start
# Open http://localhost:8080
```

Adjust the `SERVERS` JSON array to match your server URL (e.g. `http://localhost:9595/mcp` for FastMCP defaults).

### Verify Checklist

1. Plain tools still return text output unchanged.
2. The MCP-client verification in Step 5 passes (tool meta, resource MIME, no CDN string, populated `structuredContent`).
3. App tool calls render the UI in the iframe.
4. `ontoolinput` fires with the tool arguments; `ontoolresult` fires with the result.
5. Host theme/variables/fonts apply correctly across light and dark.

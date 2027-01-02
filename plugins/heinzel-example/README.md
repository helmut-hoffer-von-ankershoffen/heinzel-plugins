# heinzel-example

Show how a Heinzelmännchen plugin is built: one module with an operation, settings, a health check and a submodule.

A plugin for [Heinzelmännchen](https://github.com/helmut-hoffer-von-ankershoffen/heinzel), the open-source, AI-driven
operating system for product development teams. It lives in
[heinzel-plugins](https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins).

## Install

Start Heinzelmännchen with `uvx heinzel@latest`. In another terminal, add this plugin:

```sh
hz system plugin add example --confirm
```

`hz system update` updates the app and its plugins; `hz system plugin remove heinzel-example` removes this one.

## Use

```bash
hz example info                 # this plugin, its version and the Heinzelmännchen it runs on
hz example hello --name Ada     # a submodule collapsed into a command
hz example info --json          # every command speaks JSON, for scripts and agents
hz system info                  # includes a section contributed by this plugin
```

## Ask a Heinzel

Ask “What is the answer to everything according to the Example plugin?” A Heinzel can find the public read
`example_sample` in an ordinary chat. Its description names the question and its result supplies the answer.
The terminal command `hz example sample --json`, API route `GET /example/sample`, MCP tool `example_sample`,
Today widget and footer pane share one operation.

Use `audience="everyday"` for a public value a person should be able to ask about. Keep the access checks of
private sources. Put useful search terms in the operation's description and compute the value in the operation
so the answer stays current across surfaces.

## Develop

From the repository root: `make check-fast NAME=example` runs this plugin's edit loop; `make check NAME=example`
runs its full checks. `make build NAME=example` and `make acceptance NAME=example` verify its installed artifact.
The modules live in
`src/heinzel_example/`; read the root [AGENTS.md](../../AGENTS.md) before changing them.

## Footer pane

The example is also the teaching example for a footer icon that opens a pane. Three contributions in
`src/heinzel_example/__init__.py` do it, with no core change:

- `@module.status(source="sample", slots={"footer": True, "sidebar": True})` returns a `StatusItem` with an `icon`, a
  `detail` line (the tooltip, "Example") and `effect=Navigate(path="/?panel=example:inspector")`, the click target.
- `module.view(..., name="inspector", title="Example", source="sample")` is the pane that target opens; its
  `views/index.js` shows the value (42, the same `sample` operation as the Today widget) big. A pane is content, then a
  divider and a bottom action row only when it has actions; this one has none.
- `tests/contributions_test.py` asserts the slots, icon, tooltip, target and view.

## Today widget and its detail page

The example is also the reference for a Today card that opens its page. One argument does it:

```python
@module.widget(source="sample", order=700, detail="/?panel=example:inspector")
def today(value: int) -> MetricWidget:
    return MetricWidget(label="Example value", value=str(value))
```

`detail` is the in-app path of the page with the whole story: a panel (`/?panel=<module>:<view>`), a plugin page
(`/plugins/<module>/<view>`) or a core page such as `/doctor`. The card then shows an Open button (an arrow) in its
top-right corner, left of Hide, in the same place on every card; it is named "Open Example value" and works by click,
tap or Enter. A widget without a page leaves `detail` out and shows no Open button. A card with several views may give
one view its own page with `WidgetView(..., detail=Navigate(path=...))`; the view showing wins.

`detail` needs Heinzel 0.9.78 or later; an older core refuses the argument. The plugin therefore passes it only when
the core knows it (`_detail_options()` in `src/heinzel_example/__init__.py`), and `tests/contributions_test.py`
asserts the page on a core that has it.

Development and release commands: [repository guide](../../README.md).


<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/widget-and-status.png" alt="Demo data: the constant 42 appears in both the Today widget and sidebar status." width="960">

Demo data: the constant 42 appears in both the Today widget and sidebar status.

<img src="docs/assets/screenshots/inspector.png" alt="Demo data: open the plugin-owned inspector to see the same constant value, 42." width="960">

Demo data: open the plugin-owned inspector to see the same constant value, 42.

<img src="docs/assets/screenshots/greeting-terminal.png" alt="Demo data: greet fictional Mira with structured JSON in the app&#x27;s native terminal." width="960">

Demo data: greet fictional Mira with structured JSON in the app&#x27;s native terminal.

<img src="docs/assets/screenshots/plugin-notice.png" alt="Demo data: a seeded Example is ready notice appears in the shared in-app notification panel." width="960">

Demo data: a seeded Example is ready notice appears in the shared in-app notification panel.

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/greeting-cli.png" alt="Demo data: the typed hello operation greets fictional Mira from the CLI." width="960">

Demo data: the typed hello operation greets fictional Mira from the CLI.

<img src="docs/assets/screenshots/sample-json.png" alt="Demo data: sample returns 42 as JSON, the same constant used by the widget, status and inspector." width="960">

Demo data: sample returns 42 as JSON, the same constant used by the widget, status and inspector.

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->

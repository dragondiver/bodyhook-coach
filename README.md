# Bodyhook Coach

[Deutsch](README.de.md)

Build your own fitness coach from your Apple Health data. You run it on your own computer, with the AI model that you select.

Status: early. The [receiver](docs/receiver.md) runs and saves the data of the app. An AI model can read the [scores](docs/scores/README.md) of a day and of the last 28 days through the [MCP server](docs/mcp.md). The calculation is documented, with the source for each step. Training plans are not built yet.

## The two parts

- **Bodyhook** is an iPhone app. It reads the Apple Health data that you select and sends it to a URL that you enter. The app is a separate product and its source code is not public.
- **Bodyhook Coach** (this repository) receives the data, calculates recovery, sleep and strain, and gives an AI model access to the results through MCP.

The app and the coach have only one connection: the Bodyhook data format, which this repository [documents](docs/format.md). You can write your own receiver and use the app without the coach.

## Not a medical device

Bodyhook Coach is not a medical device and does not give medical advice. Ask a doctor about your health.

## License

[MIT](LICENSE)

# Profile

[Deutsch](profile.de.md)

Status: draft. The profile is a local file with the values that the samples do not give. The [scores](scores/README.md) use it. The code reads and checks the file. The [MCP server](mcp.md) reads it at each tool call. That document says where the file is with Docker Compose.

## File

The profile is a TOML file. The default path is `profile.local.toml` in the working directory. Set the variable `BODYHOOK_PROFILE` to use another path. Git ignores `profile.local.*`, so the file does not go into the repository.

Copy [`profile.example.toml`](../profile.example.toml), which has invented values, and change them:

```sh
cp profile.example.toml profile.local.toml
```

## Fields

Only `time_zone` is required. Delete each line that you do not want to set.

| Key | Type | Valid values | Use |
|---|---|---|---|
| `time_zone` | text | IANA name, for example `Europe/Berlin` | Day boundary, if a sample has no time zone |
| `year_of_birth` | whole number | 1900 to the current year | Estimate of the maximum heart rate |
| `sex` | text | `male` or `female` | Formula of the strain |
| `max_heart_rate` | whole number | 100 to 250 (count/min) | Strain. A measured value is better than the estimate. |
| `resting_heart_rate` | whole number | 25 to 120 (count/min), lower than `max_heart_rate` | Strain, if there is no baseline of sleeping heart rate |
| `sleep_target_hours` | number | 4 to 12 | Duration part of the sleep score. The default is 7. |
| `language` | text | `en` or `de` | Language of the texts for the reason codes. The default is `en`. |

The valid values are a convention. They find a typing error. They are not a health claim.

## Errors

The code checks the file when it reads it. An error names the file and the key. It does not repeat the value, because the value is personal. The code rejects:

- a key that it does not know,
- a missing `time_zone`,
- a value of the wrong type, for example `"190"` as `max_heart_rate`,
- a value out of range,
- a `resting_heart_rate` that is not lower than `max_heart_rate`.

The sex is not assumed. Without `sex`, the coach gives no strain number and says `no_sex` (see [strain](scores/strain.md)).

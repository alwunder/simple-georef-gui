# File-Name Schemas And Output Templates

SimpleGeorefGUI can decode structured source file names into attributes. Those attributes can then be used in exported vector features or output file-name templates.

This feature is useful when your scanned maps already follow a naming convention and the file name contains meaningful metadata.

## Why Use A File-Name Schema?

A file-name schema can help you:

- avoid retyping repeated attributes,
- keep output names consistent,
- include map identifiers in exported AOI features,
- support batch-like organization even when processing files one at a time.

## Example File Name

Suppose your input files are named like this:

```text
Anderson_OakRidge_1965_Map12.png
```

The file name might contain:

- county: `Anderson`,
- quadrangle: `OakRidge`,
- year: `1965`,
- map ID: `Map12`.

A schema tells the app how to split or interpret those parts.

## Basic Workflow

1. Choose **Attributes -> Load File Name Schema...**.
2. Select the schema JSON file.
3. Open an image whose file name matches the schema.
4. Use parsed attributes during vector export or output naming.
5. Choose **Attributes -> Set Output File Name Templates...** to configure output names.

## Output Name Templates

After a schema is loaded, output name templates can use attribute tags. For example:

```text
<county>_<quadrangle>_<year>_AOI
```

Using the example file name above, that template could produce:

```text
Anderson_OakRidge_1965_AOI
```

Templates can be configured for georeferencing JSON, vector export, and world file dialogs.

## Attribute Use During Export

Schema-derived attributes can be written to exported vector features when supported by the selected output format and available fields. This is especially useful when exported AOIs need to carry source-map metadata into GIS.

## Practical Tips

- Keep source file names consistent.
- Avoid changing naming conventions halfway through a project.
- Use clear schema field names such as `county`, `quadrangle`, `year`, or `map_id`.
- Test the schema on a few representative files before relying on it for a large collection.
- If a file name does not match the schema, check separators, spelling, missing parts, and file extension handling.

## Suggested Schema Documentation To Add Later

The exact schema format should be documented with real project examples before public release. Useful additions would include:

- a complete schema JSON example,
- supported matching/splitting rules,
- how optional or missing fields are handled,
- how parsed attributes map to export fields,
- what users see when parsing fails.

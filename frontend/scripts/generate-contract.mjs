// Genera src/shared/api/contract.ts con el OpenAPI de las rutas y el JSON Schema de los mensajes de /ws.
// Lee el código del backend sin arrancarlo y sin leer su .env. Otro intérprete de Python: variable PYTHON.
import { execFileSync } from "node:child_process";
import { existsSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { compile } from "json-schema-to-typescript";

const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
const output = fileURLToPath(new URL("../src/shared/api/contract.ts", import.meta.url));
const python =
  process.env.PYTHON ??
  [".venv/Scripts/python.exe", ".venv/bin/python"].map((path) => backend + path).find((path) => existsSync(path)) ??
  "python";

const PRINT_SCHEMAS = `
import json
from pydantic import TypeAdapter
from app.api.schemas.stream import HistoryMessage, StatusMessage, UpdateMessage
from app.core.config import Settings
from app.main import create_app
messages = TypeAdapter(HistoryMessage | UpdateMessage | StatusMessage).json_schema(mode="serialization")
print(json.dumps({"openapi": create_app(Settings(_env_file=None)).openapi(), "messages": messages}))
`;

const { openapi, messages } = JSON.parse(
  execFileSync(python, ["-c", PRINT_SCHEMAS], { cwd: backend, encoding: "utf8", maxBuffer: 1 << 25 }),
);

/** A la forma que entiende el generador: referencias a `definitions`, tuplas de JSON Schema 7 y sin títulos. */
function adapt(node, isPropertyMap = false) {
  if (Array.isArray(node)) return node.map((item) => adapt(item));
  if (node === null || typeof node !== "object") return node;
  const adapted = {};
  for (const [key, value] of Object.entries(node)) {
    if (isPropertyMap) adapted[key] = adapt(value);
    else if (key === "$ref") adapted.$ref = value.replace(/^#\/(components\/schemas|\$defs)\//, "#/definitions/");
    else if (key === "prefixItems") adapted.items = adapt(value);
    else if (key !== "title") adapted[key] = adapt(value, key === "properties");
  }
  return adapted;
}

const jsonSchema = (content) => content?.content?.["application/json"]?.schema;
const object = (properties) => ({
  type: "object",
  properties,
  required: Object.keys(properties),
  additionalProperties: false,
});

function route(operation) {
  const parameters = (place) => {
    const found = (operation.parameters ?? []).filter((parameter) => parameter.in === place);
    return {
      ...object(Object.fromEntries(found.map(({ name, schema }) => [name, schema]))),
      required: found.filter(({ required }) => required).map(({ name }) => name),
    };
  };
  const body = jsonSchema(operation.requestBody);
  return object({
    path: parameters("path"),
    query: parameters("query"),
    ...(body && { body }),
    response: jsonSchema(operation.responses["200"]),
  });
}

const routes = Object.entries(openapi.paths).flatMap(([path, operations]) =>
  Object.entries(operations).map(([method, operation]) => [`${method.toUpperCase()} ${path}`, route(operation)]),
);

const { $defs, ...message } = messages;
const schema = adapt({
  ...object({ routes: object(Object.fromEntries(routes)), message }),
  definitions: { ...openapi.components.schemas, ...$defs },
});

const types = await compile(schema, "Contract", {
  additionalProperties: false,
  bannerComment: "/* Generado con `npm run contract` a partir del backend. No se edita a mano. */",
  format: true,
  strictIndexSignatures: false,
  unreachableDefinitions: true,
  style: { printWidth: 120 },
});
writeFileSync(output, types);

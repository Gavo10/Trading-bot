import type { Contract } from "./contract";

type Routes = Contract["routes"];
export type Route = keyof Routes;
type RequestOf<R extends Route> = Omit<Routes[R], "response">;
type ResponseOf<R extends Route> = Routes[R]["response"];

/** `status` es null si no hubo respuesta. `message` ya está escrito para el usuario. */
export class ApiError extends Error {
  readonly status: number | null;

  constructor(message: string, status: number | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }

  /**
   * La petición pudo llegar a ejecutarse: 504, un fallo inesperado del servidor o ninguna respuesta. Si enviaba una
   * orden, no se debe repetir sin comprobarlo. Con 503 no se envió nada.
   */
  get isOutcomeUnknown(): boolean {
    return this.status === null || (this.status >= 500 && this.status !== 503);
  }
}

/** `detail` es un texto, salvo en los errores de validación (422), donde es una lista. */
export function errorMessage(body: unknown, status: number): string {
  const detail = typeof body === "object" && body !== null && "detail" in body ? body.detail : null;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const problems = detail.map((problem: { loc?: unknown[]; msg?: string }) =>
      [problem.loc?.at(-1), problem.msg].filter(Boolean).join(": "),
    );
    return `Datos no válidos (${problems.join("; ")})`;
  }
  return `No se pudo completar (error ${status})`;
}

function urlOf(route: Route, path: object, query: object): { method: string; url: string } {
  const [method = "", template = ""] = route.split(" ");
  let url = template;
  for (const [name, value] of Object.entries(path)) url = url.replace(`{${name}}`, encodeURIComponent(String(value)));
  const search = new URLSearchParams(
    Object.entries(query)
      .filter(([, value]) => value !== null && value !== undefined)
      .map(([name, value]) => [name, String(value)]),
  ).toString();
  return { method, url: search ? `${url}?${search}` : url };
}

/** Una sola petición: nunca se reintenta sola. */
export async function request<R extends Route>(route: R, options: RequestOf<R>): Promise<ResponseOf<R>> {
  const { method, url } = urlOf(route, options.path, options.query);
  const body = "body" in options ? options.body : undefined;
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      ...(body !== undefined && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch {
    throw new ApiError("El servidor no responde.", null);
  }
  const content: unknown = await response.json().catch(() => undefined);
  if (!response.ok) throw new ApiError(errorMessage(content, response.status), response.status);
  if (content === undefined) throw new ApiError("La respuesta del servidor llegó incompleta.", null);
  return content as ResponseOf<R>; // el contrato se genera desde el backend
}

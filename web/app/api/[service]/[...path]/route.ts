import { proxyRequest } from "../../../../lib/proxy";

export const runtime = "nodejs";

type Context = { params: Promise<{ service: string; path: string[] }> };

async function handle(request: Request, context: Context): Promise<Response> {
  const { service, path } = await context.params;
  return proxyRequest(request, service, path);
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;

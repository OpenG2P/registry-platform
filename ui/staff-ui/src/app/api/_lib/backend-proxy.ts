import "server-only";
import { NextRequest, NextResponse } from "next/server";
import { getBackendConfig } from "./backend-config";
import { BackendResponse, RequestBody } from "./backend-types";
import { createBackendRequest } from "./backend-request";
import { requireAuth } from "./requireAuth";
import { applyBackendSetCookies } from "./auth-cookies";

export type PayloadBuilder = (body: any) => RequestBody;
export type ResponseTransformer = (responseBody: any) => any;

interface BackendProxyOptions {
	req: NextRequest;
	targetEndpoint: string; // Backend API endpoint
	buildPayload?: PayloadBuilder;
	transformResponse?: ResponseTransformer; // Transforms backend response for client
	caching?: RequestInit; // this is used for Nextjs caching
	responseHeaders?: HeadersInit; // HTTP headers for client response or caching
	backend?: "default" | "masterdata" | "partneradmin";
}

const errorCodeMap: Record<string, number> = {
	"G2P-REQ-400": 400, // Bad Request
	"G2P-AUT-401": 401, // Unauthorized
	"G2P-AUT-403": 403, // Forbidden
	"G2P-REQ-404": 404, // Resource Not Found
	"G2P-AUT-404": 404, // Authentication Not Found
	"G2P-REQ-405": 405, // Method Not Allowed
	"G2P-REQ-500": 500, // Internal Server Error
};

// A kept-alive connection the API has already closed fails with one of these, with no response.
const DROPPED_CONNECTION_CODES = new Set(["UND_ERR_SOCKET", "UND_ERR_CLOSED", "ECONNRESET", "EPIPE"]);

function errorCode(error: unknown): string | undefined {
	return (error as { cause?: { code?: string } } | undefined)?.cause?.code;
}

/** A call that only reads: a GET, or an endpoint named get_… or search_… (all of them read). */
function isReadCall(method: string, endpoint: string): boolean {
	if (method === "GET") return true;
	const name = endpoint.split("?")[0].split("/").filter(Boolean).pop() ?? "";
	return /^(get|search)_/.test(name);
}

/** fetch, sent once more when a read finds its connection dropped (sending a read twice is harmless). */
async function fetchBackend(url: string, init: RequestInit, read: boolean, endpoint: string): Promise<Response> {
	try {
		return await fetch(url, init);
	} catch (error) {
		const code = errorCode(error);
		if (!read || !code || !DROPPED_CONNECTION_CODES.has(code)) throw error;
		console.warn(`Backend call ${endpoint}: connection dropped (${code}), sending it once more`);
		return fetch(url, init);
	}
}


export async function proxyToBackend({
	req,
	backend,
	targetEndpoint,
	buildPayload,
	transformResponse,
	caching,
	responseHeaders
}: BackendProxyOptions) {

	const backendConfig = getBackendConfig()
	const auth = requireAuth(req);
	if (auth instanceof NextResponse) return auth;

	try {
		const contentType = req.headers.get("content-type") || "";
		const isFormData = contentType.includes("multipart/form-data");

		let body: any = {};
		let hasRequestBody = false;
		if (req.method !== 'GET') {
			if (isFormData) {
				body = await req.formData();
				hasRequestBody = true;
			} else {
				try {
					body = await req.json();
					hasRequestBody = true;
				} catch (e) {
					// ignore JSON parse error for empty body or if already read
				}
			}
		}

		let baseUrl: string;
		switch (backend) {
			case "masterdata":
				baseUrl = backendConfig.masterdataBackendApiUrl;
				break;
			case "partneradmin":
				baseUrl = backendConfig.partnerAdminBackendApiUrl;
				break;
			default:
				baseUrl = backendConfig.backendApiUrl;
				break;
		}

		const backendUrl = `${baseUrl.replace(/\/$/, "")}${targetEndpoint}`;

		if (backend === "partneradmin") {
			const headers = { ...auth.backendHeaders };
			if (!hasRequestBody) {
				delete headers["Content-Type"];
			}
			const response = await fetchBackend(`${backendUrl}${req.nextUrl.search}`, {
				method: req.method,
				headers,
				body: hasRequestBody
					? isFormData
						? body
						: JSON.stringify(body)
					: undefined,
				...caching,
			}, isReadCall(req.method, targetEndpoint), targetEndpoint);

			const responseBody = await response.json().catch(() => ({
				statusText: response.statusText,
				code: response.status,
			}));
			const clientResponse = NextResponse.json(responseBody, {
				status: response.status,
				headers: responseHeaders,
			});
			applyBackendSetCookies(response, clientResponse);
			return clientResponse;
		}

		const fetchOptions: RequestInit = {
			method: "POST",
			...caching,
		};

		if (isFormData) {
			const { 'content-type': _, 'Content-Type': __, ...cleanHeaders } =
				auth.backendHeaders as Record<string, string>;

			fetchOptions.headers = {
				...cleanHeaders,
			};
			fetchOptions.body = body;
			// When sending FormData, the browser/runtime will automatically set
			// the Content-Type header with the correct boundary.
		}
		else {
			const defaultPayloadBuilder: PayloadBuilder = (b) => ({
				pagination_request: undefined,
				request_payload: b
			});

			const payload = (buildPayload || defaultPayloadBuilder)(body);

			const h = req.headers;
			const host = h.get("x-forwarded-host") || h.get("host");
			const proto = h.get("x-forwarded-proto") || "https";
			const origin = h.get("origin") || `${proto}://${host}`;

			const backendRequest = createBackendRequest(payload, origin);

			fetchOptions.headers = {
				...auth.backendHeaders,
				"Content-Type": "application/json",
			};
			fetchOptions.body = JSON.stringify(backendRequest);
		}

		const response = await fetchBackend(backendUrl, fetchOptions, isReadCall("POST", targetEndpoint), targetEndpoint);

		if (!response.ok) {
			return NextResponse.json(
				{ statusText: response.statusText, code: response.status },
				{ status: response.status, headers: responseHeaders },
			);
		}

		const backendResponse: BackendResponse = await response.json();

		if (backendResponse.response_header?.response_status === 'ERROR') {
			const header = backendResponse.response_header;
			const errorCode = header.response_error_code;
			const httpStatus = errorCodeMap[errorCode] ?? 400;
			const errorMessage = header.response_error_message || 'Something went wrong';

			const errorResponse = NextResponse.json(
				{ statusText: errorMessage,code: errorCode},
				{ status: httpStatus, headers: responseHeaders },
			);

			applyBackendSetCookies(response, errorResponse);
			return errorResponse;
		}

		const responseBody = backendResponse.response_body;
		const data = transformResponse
			? transformResponse(responseBody)
			: responseBody?.response_payload;

		if (data === undefined) {
			const emptyResponse = NextResponse.json(
				{ statusText: 'Empty response from backend', code: 200 },
				{ status: 200, headers: responseHeaders },
			);
			applyBackendSetCookies(response, emptyResponse);
			return emptyResponse;
		}

		const successResponse = NextResponse.json(data, {
			status: 200,
			headers: responseHeaders,
		});
		applyBackendSetCookies(response, successResponse);
		return successResponse;

	} catch (e) {
		// Say why, so a 500 here can be traced (no request or response content is logged).
		const code = errorCode(e);
		const message = e instanceof Error ? `${e.name}: ${e.message}`.slice(0, 200) : "unknown error";
		console.error(`Backend call ${targetEndpoint} failed with 500: ${message}${code ? ` (${code})` : ""}`);
		return NextResponse.json(
			{ statusText: e instanceof Error ? e.message : 'Internal Server Error', code: 500 },
			{ status: 500 },
		);
	}
}

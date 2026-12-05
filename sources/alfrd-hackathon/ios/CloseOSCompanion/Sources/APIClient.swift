import Foundation

enum APIError: LocalizedError {
    case unreachable(String)
    case http(Int, String)
    case decoding(String)

    var errorDescription: String? {
        switch self {
        case .unreachable(let base):
            return "Cannot reach CloseOS server at \(base)"
        case .http(let code, let path):
            return "Server returned HTTP \(code) for \(path)"
        case .decoding(let detail):
            return "Unexpected response: \(detail)"
        }
    }
}

/// Resolves the backend base URL.
/// Order: user override (Connection sheet, UserDefaults) > env var > build default.
/// Build default: Simulator -> 127.0.0.1 (shares the Mac's loopback);
/// device -> the Mac's LAN IP stamped into Info.plist at build time.
enum ServerConfig {
    static let overrideKey = "closeos.apiBaseURL"

    static var buildDefault: String {
        #if targetEnvironment(simulator)
        return (Bundle.main.object(forInfoDictionaryKey: "CloseOSAPIBaseURL") as? String) ?? "http://127.0.0.1:8000"
        #else
        return (Bundle.main.object(forInfoDictionaryKey: "CloseOSDeviceAPIBaseURL") as? String) ?? "http://10.201.91.105:8000"
        #endif
    }

    static var override: String? {
        get {
            let v = UserDefaults.standard.string(forKey: overrideKey)?.trimmingCharacters(in: .whitespacesAndNewlines)
            return (v?.isEmpty ?? true) ? nil : v
        }
        set { UserDefaults.standard.set(newValue, forKey: overrideKey) }
    }

    static var current: String {
        override ?? ProcessInfo.processInfo.environment["CLOSEOS_API_BASE_URL"] ?? buildDefault
    }

    /// Accepts "10.0.0.5:8000", "host", or a full URL; strips trailing slashes.
    static func normalize(_ raw: String) -> String? {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if !s.lowercased().hasPrefix("http://") && !s.lowercased().hasPrefix("https://") { s = "http://" + s }
        while s.hasSuffix("/") { s.removeLast() }
        guard let url = URL(string: s), url.host != nil else { return nil }
        return s
    }
}

/// Thin async client for the CloseOS FastAPI backend. Money stays as decimal strings end to end.
struct APIClient {
    static let shared = APIClient()

    var baseURL: URL { URL(string: ServerConfig.current) ?? URL(string: "http://127.0.0.1:8000")! }

    /// Explicit base for connection tests from the settings sheet.
    var fixedBase: URL? = nil

    init(base: URL? = nil) { fixedBase = base }

    private var effectiveBase: URL { fixedBase ?? baseURL }

    private var session: URLSession {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 20
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: cfg)
    }

    func get<T: Decodable>(_ path: String, bearerToken: String? = nil, as type: T.Type = T.self) async throws -> T {
        try await send(path, method: "GET", body: nil, bearerToken: bearerToken)
    }

    func post<T: Decodable>(
        _ path: String, body: [String: String]? = nil, bearerToken: String? = nil, as type: T.Type = T.self
    ) async throws -> T {
        let data = try body.map { try JSONSerialization.data(withJSONObject: $0) }
        return try await send(path, method: "POST", body: data, contentType: "application/json", bearerToken: bearerToken)
    }

    func postMultipart<T: Decodable>(
        path: String,
        fields: [String: String],
        fileField: String,
        filename: String,
        mimeType: String,
        fileData: Data,
        bearerToken: String? = nil,
        as type: T.Type = T.self
    ) async throws -> T {
        let headerValues = Array(fields.keys) + [fileField, filename, mimeType]
        let unsafe = CharacterSet.controlCharacters.union(CharacterSet(charactersIn: "\"\\"))
        guard headerValues.allSatisfy({ !$0.isEmpty && $0.rangeOfCharacter(from: unsafe) == nil }) else {
            throw APIError.decoding("Invalid upload metadata")
        }

        let boundary = "CloseOS-" + UUID().uuidString
        var body = Data()
        for (name, value) in fields.sorted(by: { $0.key < $1.key }) {
            body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n".utf8))
        }
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(fileField)\"; filename=\"\(filename)\"\r\nContent-Type: \(mimeType)\r\n\r\n".utf8))
        body.append(fileData)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        return try await send(
            path, method: "POST", body: body,
            contentType: "multipart/form-data; boundary=\(boundary)", bearerToken: bearerToken
        )
    }

    private func send<T: Decodable>(
        _ path: String, method: String, body: Data?, contentType: String? = nil, bearerToken: String?
    ) async throws -> T {
        let baseURL = effectiveBase
        guard let url = URL(string: path, relativeTo: baseURL) else {
            throw APIError.unreachable(baseURL.absoluteString)
        }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        if let bearerToken, !bearerToken.isEmpty {
            req.setValue("Bearer \(bearerToken)", forHTTPHeaderField: "Authorization")
        }
        if let body {
            req.httpBody = body
            req.setValue(contentType, forHTTPHeaderField: "Content-Type")
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: req)
        } catch {
            try Task.checkCancellation()
            throw APIError.unreachable(baseURL.absoluteString)
        }
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            throw APIError.http(http.statusCode, path)
        }
        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch let DecodingError.keyNotFound(key, ctx) {
            throw APIError.decoding("missing \(key.stringValue) at \(ctx.codingPath.map(\.stringValue).joined(separator: "."))")
        } catch let DecodingError.typeMismatch(_, ctx) {
            throw APIError.decoding("type mismatch at \(ctx.codingPath.map(\.stringValue).joined(separator: "."))")
        } catch {
            throw APIError.decoding(String(describing: error))
        }
    }
}

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const CACHE_PREFIX = "wsn_cache_";

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchWithTimeoutAndRetry(endpoint, options = {}, { retries = 2, timeoutMs = 12000 } = {}) {
  let lastError;
  for (let attempt = 0; attempt <= retries; attempt++) {
    const controller = new AbortController();
    const timerId = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(`${API_BASE_URL}${endpoint}`, {
        ...options,
        signal: controller.signal,
      });
      clearTimeout(timerId);

      if (!response.ok) {
        let errorMsg = `API Error: ${response.status} ${response.statusText}`;
        try {
          const errJson = await response.json();
          if (errJson && errJson.detail) {
            errorMsg = errJson.detail;
          }
        } catch (e) {}
        const err = new Error(errorMsg);
        err.status = response.status;
        // Retry only on 5xx server/DB errors
        if (response.status >= 500 && attempt < retries) {
          lastError = err;
          await sleep(1000 * Math.pow(2, attempt));
          continue;
        }
        throw err;
      }
      return response;
    } catch (error) {
      clearTimeout(timerId);
      lastError = error.name === "AbortError"
        ? new Error(`Request timed out after ${timeoutMs / 1000}s`)
        : error;
      if (attempt < retries && (!error.status || error.status >= 500)) {
        await sleep(1000 * Math.pow(2, attempt));
        continue;
      }
      throw lastError;
    }
  }
  throw lastError;
}

async function fetchFromApi(endpoint, options = {}) {
  try {
    const response = await fetchWithTimeoutAndRetry(endpoint, options, { retries: 1, timeoutMs: 12000 });
    return await response.json();
  } catch (error) {
    console.error(`Fetch failed for ${endpoint}:`, error);
    throw error;
  }
}

function readLocalCache(cacheKey) {
  try {
    const raw = localStorage.getItem(`${CACHE_PREFIX}${cacheKey}`);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeLocalCache(cacheKey, data, updatedAt) {
  try {
    localStorage.setItem(`${CACHE_PREFIX}${cacheKey}`, JSON.stringify({ data, updatedAt }));
  } catch {
    // Ignore storage quota errors
  }
}

async function fetchWithCache(cacheKey, endpoint, options = {}) {
  try {
    const response = await fetchWithTimeoutAndRetry(endpoint, options, { retries: 2, timeoutMs: 12000 });
    const dataSource = response.headers.get("X-Data-Source") || "live";
    const cacheTs = response.headers.get("X-Cache-Timestamp") || new Date().toISOString();
    const data = await response.json();

    if (dataSource === "cache") {
      return { data, isCached: true, cachedAt: cacheTs, source: "backend-cache" };
    }

    writeLocalCache(cacheKey, data, cacheTs);
    return { data, isCached: false, cachedAt: cacheTs, source: "live" };
  } catch (error) {
    const cached = readLocalCache(cacheKey);
    if (cached && cached.data !== undefined) {
      return {
        data: cached.data,
        isCached: true,
        cachedAt: cached.updatedAt,
        source: "local-cache",
        errorMessage: error.message,
      };
    }
    throw error;
  }
}

export const wsnApi = {
  getHealth: () => fetchFromApi("/api/health"),
  getNodes: () => fetchFromApi("/api/nodes"),
  getLiveData: () => fetchFromApi("/api/live-data"),
  getAnomalies: (limit = 50) => fetchFromApi(`/api/anomalies?limit=${limit}`),
  getTempPredictions: (limit = 100) => fetchFromApi(`/api/predictions/temperature?limit=${limit}`),
  getHumidityPredictions: (limit = 100) => fetchFromApi(`/api/predictions/humidity?limit=${limit}`),
  getAnalyticsSummary: () => fetchFromApi("/api/analytics/summary"),
  getAnalyticsSummaryResilient: () => fetchWithCache("analytics_summary", "/api/analytics/summary"),
  getAnomaliesResilient: (limit = 50) => fetchWithCache(`anomalies_${limit}`, `/api/anomalies?limit=${limit}`),
  getNetworkHealthHistoryResilient: (limit = 150) =>
    fetchWithCache(`network_health_history_${limit}`, `/api/analytics/network-health-history?limit=${limit}`),
  getAlerts: (includeHistory = true, limit = 50) => 
    fetchFromApi(`/api/alerts?include_history=${includeHistory}&limit=${limit}`),
  getNetworkHealth: () => fetchFromApi("/api/network-health"),
  getNetworkPredictions: (limit = 100) => fetchFromApi(`/api/network-predictions?limit=${limit}`),
  getSystemScore: () => fetchFromApi("/api/system-score"),
  getNetworkHealthHistory: (limit = 150) => fetchFromApi(`/api/analytics/network-health-history?limit=${limit}`),
  getSettings: () => fetchFromApi("/api/settings"),
  updateSettings: (payload) => fetchFromApi("/api/settings", {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  }),
  getSystemSummaryText: async () => {
    const response = await fetch(`${API_BASE_URL}/api/reports/system-summary`);
    if (!response.ok) throw new Error("Failed to fetch system summary preview.");
    return await response.text();
  },
  getModelsAll: () => fetchFromApi("/api/models"),
  getModelsCurrent: () => fetchFromApi("/api/models/current"),
  getModelsHistory: () => fetchFromApi("/api/models/history"),
  getModelsStatus: () => fetchFromApi("/api/models/status"),
  // Digital Twins
  getTwins: () => fetchFromApi("/api/twins"),
  getTwinsSummary: () => fetchFromApi("/api/twins/summary"),
  getTwin: (nodeId) => fetchFromApi(`/api/twins/${encodeURIComponent(nodeId)}`),
  // Operational Decision Support (ODSS) Forecasts
  getAllForecasts: (horizon = 72, step = 3) => fetchFromApi(`/api/predictions/forecast?horizon=${horizon}&step=${step}`),
  getNodeForecast: (nodeId, horizon = 72, step = 3) => fetchFromApi(`/api/predictions/forecast/${encodeURIComponent(nodeId)}?horizon=${horizon}&step=${step}`),
};

export const EXPORT_URLS = {
  telemetry: `${API_BASE_URL}/api/export/telemetry`,
  alerts: `${API_BASE_URL}/api/export/alerts`,
  prediction: (type) => `${API_BASE_URL}/api/export/predictions?type=${type}`,
  reportAnomaly: `${API_BASE_URL}/api/export/report/anomaly`,
  reportHealth: `${API_BASE_URL}/api/export/report/network-health`,
  systemSummary: `${API_BASE_URL}/api/reports/system-summary`
};

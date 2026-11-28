import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  AppBar,
  Button,
  Chip,
  CircularProgress,
  createTheme,
  CssBaseline,
  InputAdornment,
  Snackbar,
  TextField,
  ThemeProvider,
  Toolbar,
  Typography,
} from "@mui/material";
import RefreshIcon from "@mui/icons-material/Refresh";
import SearchIcon from "@mui/icons-material/Search";
import FiberManualRecordIcon from "@mui/icons-material/FiberManualRecord";
import {
  fetchPipelineStatus,
  fetchSummaries,
  fetchSummaryDetail,
  triggerPipelineScan,
} from "./api/client";
import { SummaryView } from "./components/SummaryView";
import { useSummaryStream } from "./hooks/useSummaryStream";
import type { SummaryDetail, SummaryListItem } from "./types/marketpulse";

const darkTheme = createTheme({
  palette: {
    mode: "dark",
    primary: { main: "#38bdf8" },
    background: {
      default: "#0b1120",
      paper: "#111827",
    },
  },
  typography: {
    fontFamily: '"Inter", system-ui, -apple-system, sans-serif',
  },
});

export default function App() {
  const [summaries, setSummaries] = useState<SummaryListItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<SummaryDetail | null>(null);
  const [search, setSearch] = useState("");
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [pipelineRunning, setPipelineRunning] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    try {
      const [items, status] = await Promise.all([
        fetchSummaries(),
        fetchPipelineStatus(),
      ]);
      setSummaries(items);
      setPipelineRunning(status.running);
      if (items.length > 0) {
        setSelectedId((prev) => prev ?? items[0].id);
      }
    } catch {
      setToast("Failed to load summaries from backend API.");
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (selectedId === null) {
      setSelectedDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchSummaryDetail(selectedId)
      .then((detail) => {
        if (!cancelled) setSelectedDetail(detail);
      })
      .catch(() => {
        if (!cancelled) setToast("Could not load summary details.");
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const wsStatus = useSummaryStream({
    onNewSummary: (incoming) => {
      setSummaries((prev) => {
        const filtered = prev.filter((item) => item.id !== incoming.id);
        return [incoming, ...filtered];
      });
      setSelectedId(incoming.id);
      setSelectedDetail(incoming);
      setToast(`New concall summary received: ${incoming.symbol} (${incoming.quarter})`);
    },
    onPipelineStateChange: (running) => {
      setPipelineRunning(running);
    },
  });

  const filteredSummaries = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return summaries;
    return summaries.filter(
      (s) =>
        s.symbol.toLowerCase().includes(q) ||
        s.company_name.toLowerCase().includes(q) ||
        s.quarter.toLowerCase().includes(q)
    );
  }, [summaries, search]);

  const handleScanNow = async () => {
    try {
      await triggerPipelineScan(7);
      setPipelineRunning(true);
      setToast("Live NSE/BSE scan started in background.");
    } catch {
      setToast("Failed to trigger pipeline scan.");
    }
  };

  return (
    <ThemeProvider theme={darkTheme}>
      <CssBaseline />
      <div className="min-h-screen flex flex-col bg-[#0b1120]">
        <AppBar
          position="sticky"
          elevation={0}
          sx={{
            backgroundColor: "#0f172a",
            borderBottom: "1px solid #1e293b",
          }}
        >
          <Toolbar className="flex justify-between gap-4">
            <div className="flex items-center gap-3">
              <Typography variant="h6" sx={{ fontWeight: 700 }} color="primary">
                MarketPulse AI
              </Typography>
              <Typography variant="caption" color="text.secondary" className="hidden sm:inline">
                Real-Time Indian Earnings Concall Intelligence
              </Typography>
            </div>

            <div className="flex items-center gap-3">
              <Chip
                size="small"
                icon={
                  <FiberManualRecordIcon
                    sx={{
                      fontSize: 10,
                      color:
                        wsStatus === "connected"
                          ? "#22c55e"
                          : wsStatus === "connecting"
                          ? "#f59e0b"
                          : "#ef4444",
                    }}
                  />
                }
                label={
                  wsStatus === "connected"
                    ? "Live WS Connected"
                    : wsStatus === "connecting"
                    ? "Connecting..."
                    : "WS Disconnected"
                }
                variant="outlined"
              />

              <Button
                size="small"
                variant="contained"
                disabled={pipelineRunning}
                startIcon={
                  pipelineRunning ? (
                    <CircularProgress size={14} color="inherit" />
                  ) : (
                    <RefreshIcon fontSize="small" />
                  )
                }
                onClick={handleScanNow}
              >
                {pipelineRunning ? "Scanning..." : "Scan Now"}
              </Button>
            </div>
          </Toolbar>
        </AppBar>

        <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 max-w-[1600px] w-full mx-auto">
          {/* Left Sidebar */}
          <aside className="lg:col-span-4 xl:col-span-3 border-r border-slate-800 p-4 space-y-4">
            <TextField
              fullWidth
              size="small"
              placeholder="Filter symbol, company, quarter..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              slotProps={{
                input: {
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchIcon fontSize="small" />
                    </InputAdornment>
                  ),
                },
              }}
            />

            <div className="text-xs uppercase tracking-wider text-slate-400 px-1">
              Processed Concalls ({filteredSummaries.length})
            </div>

            {loadingList ? (
              <div className="flex justify-center py-10">
                <CircularProgress size={24} />
              </div>
            ) : filteredSummaries.length === 0 ? (
              <div className="text-sm text-slate-400 p-4 border border-slate-800 rounded-lg">
                No summaries yet. Click <strong>Scan Now</strong> or run{" "}
                <code>scripts/sync_db.py</code>.
              </div>
            ) : (
              <div className="space-y-2">
                {filteredSummaries.map((item) => {
                  const active = item.id === selectedId;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      className={`w-full text-left p-3.5 rounded-lg border transition-colors cursor-pointer ${
                        active
                          ? "border-sky-500 bg-slate-800/90"
                          : "border-slate-800 bg-slate-900/60 hover:bg-slate-800/60 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span className="font-semibold text-slate-100 text-sm">
                          {item.symbol}
                        </span>
                        <span className="text-xs text-sky-400 font-medium">
                          {item.quarter}
                        </span>
                      </div>
                      <div className="text-xs text-slate-400 truncate">
                        {item.company_name}
                      </div>
                      <div className="flex items-center justify-between mt-2 text-[11px] text-slate-500">
                        <span>{item.exchange}</span>
                        <span>{item.call_date || "Recent"}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </aside>

          {/* Main Summary Pane */}
          <main className="lg:col-span-8 xl:col-span-9 p-6">
            {loadingDetail ? (
              <div className="flex justify-center py-20">
                <CircularProgress />
              </div>
            ) : selectedDetail ? (
              <SummaryView summary={selectedDetail} />
            ) : (
              <div className="text-center py-24 text-slate-400">
                Select a company concall on the left to read its AI summary.
              </div>
            )}
          </main>
        </div>

        <Snackbar
          open={Boolean(toast)}
          autoHideDuration={4500}
          onClose={() => setToast(null)}
          anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
        >
          <Alert severity="info" onClose={() => setToast(null)} variant="filled">
            {toast}
          </Alert>
        </Snackbar>
      </div>
    </ThemeProvider>
  );
}
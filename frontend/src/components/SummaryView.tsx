import { useState } from "react";
import {
  Box,
  Button,
  Chip,
  Divider,
  Paper,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  Typography,
} from "@mui/material";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import type { SummaryDetail } from "../types/marketpulse";

interface SummaryViewProps {
  summary: SummaryDetail;
}

function toneColor(
  tone: string
): "success" | "info" | "warning" | "error" | "default" {
  const lower = tone.toLowerCase();
  if (lower.includes("bullish")) return "success";
  if (lower.includes("optimistic")) return "info";
  if (lower.includes("cautious")) return "warning";
  if (lower.includes("bearish")) return "error";
  return "default";
}

export function SummaryView({ summary }: SummaryViewProps) {
  const [tab, setTab] = useState<"structured" | "markdown" | "json">("structured");
  const [copied, setCopied] = useState(false);
  const data = summary.summary_json;

  const handleCopy = async () => {
    const text =
      tab === "json"
        ? JSON.stringify(data, null, 2)
        : summary.summary_markdown;
    await navigator.clipboard.writeText(text);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <Paper
        elevation={0}
        className="border border-slate-800 bg-slate-900/80 p-6 rounded-xl"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-1">
              <Typography variant="h5" sx={{ fontWeight: 700 }} color="text.primary">
                {summary.company_name}
              </Typography>
              <Chip label={summary.symbol} size="small" variant="outlined" />
              <Chip label={summary.quarter} size="small" color="primary" />
              <Chip
                label={summary.management_tone}
                size="small"
                color={toneColor(summary.management_tone)}
              />
            </div>
            <Typography variant="body2" color="text.secondary">
              Call Date: {summary.call_date || "N/A"} · Source: {summary.exchange}
              {summary.page_count ? ` · ${summary.page_count} pages` : ""} · Model:{" "}
              {summary.model_name}
            </Typography>
          </div>

          <div className="flex items-center gap-2">
            <Button
              size="small"
              variant="outlined"
              startIcon={<ContentCopyIcon fontSize="small" />}
              onClick={handleCopy}
            >
              {copied ? "Copied" : tab === "json" ? "Copy JSON" : "Copy MD"}
            </Button>
            {summary.source_url && (
              <Button
                size="small"
                variant="contained"
                endIcon={<OpenInNewIcon fontSize="small" />}
                href={summary.source_url}
                target="_blank"
                rel="noreferrer"
              >
                Source PDF
              </Button>
            )}
          </div>
        </div>

        <Box sx={{ borderBottom: 1, borderColor: "divider", mt: 3 }}>
          <Tabs
            value={tab}
            onChange={(_, val) => setTab(val)}
            textColor="primary"
            indicatorColor="primary"
          >
            <Tab label="Structured Analysis" value="structured" />
            <Tab label="Markdown" value="markdown" />
            <Tab label="Raw JSON" value="json" />
          </Tabs>
        </Box>
      </Paper>

      {tab === "structured" && (
        <div className="space-y-5">
          {/* TL;DR */}
          <SectionCard title="TL;DR">
            <ul className="list-disc pl-5 space-y-2 text-slate-200 text-sm leading-relaxed">
              {(data.tldr || []).map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </SectionCard>

          {/* Key Metrics */}
          {data.key_metrics?.length > 0 && (
            <SectionCard title={`Key Metrics (${data.key_metrics.length})`}>
              <TableContainer>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Metric</TableCell>
                      <TableCell>Value</TableCell>
                      <TableCell>Context</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {data.key_metrics.map((m, idx) => (
                      <TableRow key={idx}>
                        <TableCell sx={{ fontWeight: 600 }}>{m.metric}</TableCell>
                        <TableCell sx={{ color: "#38bdf8", fontWeight: 600 }}>
                          {m.value}
                        </TableCell>
                        <TableCell sx={{ color: "text.secondary" }}>
                          {m.context}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </SectionCard>
          )}

          {/* Management Commentary & Guidance */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <SectionCard title="Management Commentary">
              <ul className="list-disc pl-5 space-y-2 text-slate-300 text-sm leading-relaxed">
                {(data.management_commentary || []).map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </SectionCard>

            <SectionCard title="Guidance & Outlook">
              <ul className="list-disc pl-5 space-y-2 text-slate-300 text-sm leading-relaxed">
                {(data.guidance || []).map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </SectionCard>
          </div>

          {/* Segment Performance */}
          {data.segment_performance?.length > 0 && (
            <SectionCard title="Segment / Vertical Performance">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {data.segment_performance.map((seg, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-800 bg-slate-950/60 p-4"
                  >
                    <div className="font-semibold text-sky-400 text-sm mb-1">
                      {seg.segment}
                    </div>
                    <p className="text-slate-300 text-sm leading-relaxed m-0">
                      {seg.notes}
                    </p>
                  </div>
                ))}
              </div>
            </SectionCard>
          )}

          {/* Notable Q&A */}
          {data.notable_qa?.length > 0 && (
            <SectionCard title="Notable Analyst Q&A">
              <div className="space-y-4">
                {data.notable_qa.map((qa, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-2"
                  >
                    <div className="text-xs uppercase tracking-wide text-slate-400">
                      {qa.asked_by || "Analyst"}
                    </div>
                    <div className="text-sm font-semibold text-slate-100">
                      Q: {qa.question}
                    </div>
                    <Divider />
                    <div className="text-sm text-slate-300 leading-relaxed">
                      <span className="font-semibold text-emerald-400">A: </span>
                      {qa.answer}
                    </div>
                  </div>
                ))}
              </div>
            </SectionCard>
          )}

          {/* Risks */}
          {data.risks?.length > 0 && (
            <SectionCard title="Risks & Concerns">
              <ul className="list-disc pl-5 space-y-2 text-amber-200/90 text-sm leading-relaxed">
                {data.risks.map((risk, idx) => (
                  <li key={idx}>{risk}</li>
                ))}
              </ul>
            </SectionCard>
          )}
        </div>
      )}

      {tab === "markdown" && (
        <Paper
          elevation={0}
          className="border border-slate-800 bg-slate-900/80 p-6 rounded-xl"
        >
          <pre className="whitespace-pre-wrap text-sm text-slate-200 font-mono leading-relaxed m-0">
            {summary.summary_markdown}
          </pre>
        </Paper>
      )}

      {tab === "json" && (
        <Paper
          elevation={0}
          className="border border-slate-800 bg-slate-900/80 p-6 rounded-xl"
        >
          <pre className="overflow-x-auto text-xs text-sky-200 font-mono leading-relaxed m-0">
            {JSON.stringify(data, null, 2)}
          </pre>
        </Paper>
      )}
    </div>
  );
}

function SectionCard({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <Paper
      elevation={0}
      className="border border-slate-800 bg-slate-900/80 p-5 rounded-xl"
    >
        <Typography
          variant="subtitle1"
          sx={{ fontWeight: 700 }}
          className="mb-3 text-slate-100"
        >
        {title}
      </Typography>
      {children}
    </Paper>
  );
}
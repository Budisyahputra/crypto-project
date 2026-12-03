"use client";

import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  type IChartApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { BacktestTradeItem, CandlePoint } from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";

interface SwingCandleChartProps {
  candles: CandlePoint[];
  trades?: BacktestTradeItem[];
  height?: number;
}

export function SwingCandleChart({
  candles,
  trades = [],
  height = 460,
}: SwingCandleChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const { theme } = useApp();
  const isDark = theme === "dark";

  useEffect(() => {
    const container = containerRef.current;
    if (!container || candles.length === 0) return;

    const chart: IChartApi = createChart(container, {
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#111827" : "#FFFFFF" },
        textColor: isDark ? "#94A3B8" : "#64748B",
      },
      grid: {
        vertLines: { color: isDark ? "#1E293B" : "#F1F5F9" },
        horzLines: { color: isDark ? "#1E293B" : "#F1F5F9" },
      },
      width: container.clientWidth,
      height,
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderColor: isDark ? "#1F2937" : "#E2E8F0",
      },
      rightPriceScale: {
        borderColor: isDark ? "#1F2937" : "#E2E8F0",
      },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10B981",
      downColor: "#F43F5E",
      borderUpColor: "#10B981",
      borderDownColor: "#F43F5E",
      wickUpColor: "#10B981",
      wickDownColor: "#F43F5E",
    });

    candleSeries.setData(
      candles.map((c) => ({
        time: c.time as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      }))
    );

    const ema20Points = candles
      .filter((c) => c.ema_20 != null)
      .map((c) => ({ time: c.time as UTCTimestamp, value: c.ema_20 as number }));
    if (ema20Points.length > 0) {
      const ema20 = chart.addLineSeries({
        color: "#F59E0B",
        lineWidth: 2,
        title: "EMA 20",
      });
      ema20.setData(ema20Points);
    }

    const ema50Points = candles
      .filter((c) => c.ema_50 != null)
      .map((c) => ({ time: c.time as UTCTimestamp, value: c.ema_50 as number }));
    if (ema50Points.length > 0) {
      const ema50 = chart.addLineSeries({
        color: "#0EA5E9",
        lineWidth: 2,
        title: "EMA 50",
      });
      ema50.setData(ema50Points);
    }

    const ema200Points = candles
      .filter((c) => c.ema_200 != null)
      .map((c) => ({ time: c.time as UTCTimestamp, value: c.ema_200 as number }));
    if (ema200Points.length > 0) {
      const ema200 = chart.addLineSeries({
        color: "#6E78F7",
        lineWidth: 2,
        title: "EMA 200",
      });
      ema200.setData(ema200Points);
    }

    if (trades.length > 0) {
      const markers: SeriesMarker<Time>[] = [];
      for (const t of trades) {
        const entrySec = Math.floor(new Date(t.entry_time).getTime() / 1000) as UTCTimestamp;
        const exitSec = Math.floor(new Date(t.exit_time).getTime() / 1000) as UTCTimestamp;
        markers.push({
          time: entrySec,
          position: "belowBar",
          color: "#10B981",
          shape: "arrowUp",
          text: `BUY ${t.entry_price}`,
        });
        markers.push({
          time: exitSec,
          position: "aboveBar",
          color: t.pnl_usd >= 0 ? "#4F56D9" : "#F43F5E",
          shape: "arrowDown",
          text: `${t.close_reason.toUpperCase()} (${t.pnl_pct >= 0 ? "+" : ""}${t.pnl_pct.toFixed(1)}%)`,
        });
      }
      markers.sort((a, b) => Number(a.time) - Number(b.time));
      candleSeries.setMarkers(markers);
    }

    chart.timeScale().fitContent();

    const handleResize = () => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", handleResize);
    return () => {
      window.removeEventListener("resize", handleResize);
      chart.remove();
    };
  }, [candles, trades, height, isDark]);

  if (candles.length === 0) {
    return (
      <div
        style={{ height }}
        className="surface-card flex items-center justify-center text-sm text-slate-400"
      >
        Loading live Spot candles...
      </div>
    );
  }

  return (
    <div className="surface-card overflow-hidden">
      <div className="flex flex-wrap items-center gap-4 border-b border-slate-100 px-4 py-2.5 text-xs font-medium text-slate-500 dark:border-slate-800 dark:text-slate-400">
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-amber-500" /> EMA 20
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-sky-500" /> EMA 50
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-indigo-500" /> EMA 200
        </span>
      </div>
      <div ref={containerRef} className="w-full" />
    </div>
  );
}

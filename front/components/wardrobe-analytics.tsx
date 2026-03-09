"use client"

import { useMemo } from "react"
import {
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
} from "recharts"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart"
import type { ClothingItem } from "@/lib/wardrobe-data"
import { categories } from "@/lib/wardrobe-data"

interface WardrobeAnalyticsProps {
  items: ClothingItem[]
}

// 定义图表颜色
const COLORS = [
  "#2563eb", // blue-600
  "#dc2626", // red-600
  "#16a34a", // green-600
  "#ca8a04", // yellow-600
  "#9333ea", // purple-600
  "#ea580c", // orange-600
  "#0891b2", // cyan-600
  "#be185d", // pink-600
]

const COLOR_MAP: Record<string, string> = {
  "黑色": "#1a1a1a",
  "白色": "#e5e5e5",
  "灰色": "#6b7280",
  "米色": "#d4c5a9",
  "棕色": "#92400e",
  "卡其色": "#a3a38c",
  "红色": "#dc2626",
  "粉色": "#f472b6",
  "橙色": "#f97316",
  "黄色": "#eab308",
  "蓝色": "#2563eb",
  "藏青色": "#1e3a5f",
  "绿色": "#16a34a",
  "军绿色": "#4d7c0f",
}

const SEASON_COLORS: Record<string, string> = {
  "春季": "#22c55e",
  "夏季": "#f59e0b",
  "秋季": "#f97316",
  "冬季": "#3b82f6",
  "四季": "#8b5cf6",
}

export function WardrobeAnalytics({ items }: WardrobeAnalyticsProps) {
  // 按分类统计
  const categoryData = useMemo(() => {
    const counts: Record<string, number> = {}
    items.forEach(item => {
      const label = categories.find(c => c.id === item.category)?.label || item.category
      counts[label] = (counts[label] || 0) + 1
    })
    return Object.entries(counts)
      .map(([name, value]) => ({ name, value }))
      .sort((a, b) => b.value - a.value)
  }, [items])

  // 按颜色统计
  const colorData = useMemo(() => {
    const counts: Record<string, number> = {}
    items.forEach(item => {
      counts[item.color] = (counts[item.color] || 0) + 1
    })
    return Object.entries(counts)
      .map(([name, value]) => ({
        name,
        value,
        fill: COLOR_MAP[name] || "#9ca3af"
      }))
      .sort((a, b) => b.value - a.value)
  }, [items])

  // 按品牌统计（取前8个）
  const brandData = useMemo(() => {
    const counts: Record<string, number> = {}
    items.forEach(item => {
      if (item.brand) {
        counts[item.brand] = (counts[item.brand] || 0) + 1
      }
    })
    return Object.entries(counts)
      .map(([name, value]) => ({ name, value }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 8)
  }, [items])

  // 按季节统计
  const seasonData = useMemo(() => {
    const counts: Record<string, number> = {}
    items.forEach(item => {
      item.season.forEach(s => {
        counts[s] = (counts[s] || 0) + 1
      })
    })
    return Object.entries(counts)
      .map(([name, value]) => ({
        name,
        value,
        fill: SEASON_COLORS[name] || "#9ca3af"
      }))
      .sort((a, b) => b.value - a.value)
  }, [items])

  // 穿着频率统计
  const wearFrequencyData = useMemo(() => {
    const ranges = [
      { range: "0次", min: 0, max: 0 },
      { range: "1-5次", min: 1, max: 5 },
      { range: "6-10次", min: 6, max: 10 },
      { range: "11-20次", min: 11, max: 20 },
      { range: "20次以上", min: 21, max: Infinity },
    ]

    return ranges.map(({ range, min, max }) => ({
      name: range,
      value: items.filter(item => item.wearCount >= min && item.wearCount <= max).length
    }))
  }, [items])

  // 最常穿和最少穿的衣物
  const mostWorn = useMemo(() => {
    return [...items].sort((a, b) => b.wearCount - a.wearCount).slice(0, 5)
  }, [items])

  const leastWorn = useMemo(() => {
    return [...items]
      .filter(i => i.wearCount === 0)
      .sort((a, b) => new Date(a.addedDate).getTime() - new Date(b.addedDate).getTime())
      .slice(0, 5)
  }, [items])

  if (items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-16 text-center">
        <p className="text-muted-foreground">添加一些衣物后查看衣柜分析</p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* 分类和颜色分布 - 饼图 */}
      <div className="grid gap-6 md:grid-cols-2">
        {/* 分类分布 */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">分类分布</CardTitle>
          </CardHeader>
          <CardContent>
            <ChartContainer
              config={{
                value: { label: "数量" }
              }}
              className="h-[250px]"
            >
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={categoryData}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={80}
                    paddingAngle={2}
                    dataKey="value"
                    nameKey="name"
                    label={({ name, percent }) => `${name} ${(percent * 100).toFixed(0)}%`}
                    labelLine={false}
                  >
                    {categoryData.map((_, index) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <ChartTooltip content={<ChartTooltipContent />} />
                </PieChart>
              </ResponsiveContainer>
            </ChartContainer>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {categoryData.map((item, index) => (
                <div key={item.name} className="flex items-center gap-1.5 text-xs">
                  <div
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: COLORS[index % COLORS.length] }}
                  />
                  <span className="text-muted-foreground">{item.name}</span>
                  <span className="font-medium text-foreground">{item.value}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* 颜色分布 */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">颜色分布</CardTitle>
          </CardHeader>
          <CardContent>
            <ChartContainer
              config={{
                value: { label: "数量" }
              }}
              className="h-[250px]"
            >
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={colorData}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={80}
                    paddingAngle={2}
                    dataKey="value"
                    nameKey="name"
                  >
                    {colorData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.fill} stroke="#fff" strokeWidth={1} />
                    ))}
                  </Pie>
                  <ChartTooltip content={<ChartTooltipContent />} />
                </PieChart>
              </ResponsiveContainer>
            </ChartContainer>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {colorData.slice(0, 8).map((item) => (
                <div key={item.name} className="flex items-center gap-1.5 text-xs">
                  <div
                    className="h-2.5 w-2.5 rounded-full border"
                    style={{ backgroundColor: item.fill }}
                  />
                  <span className="text-muted-foreground">{item.name}</span>
                  <span className="font-medium text-foreground">{item.value}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* 品牌和季节分布 - 条形图 */}
      <div className="grid gap-6 md:grid-cols-2">
        {/* 品牌分布 */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">品牌分布</CardTitle>
          </CardHeader>
          <CardContent>
            {brandData.length > 0 ? (
              <ChartContainer
                config={{
                  value: { label: "数量", color: "#2563eb" }
                }}
                className="h-[250px]"
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={brandData} layout="vertical" margin={{ left: 0, right: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                    <XAxis type="number" />
                    <YAxis
                      type="category"
                      dataKey="name"
                      width={80}
                      tick={{ fontSize: 12 }}
                    />
                    <ChartTooltip content={<ChartTooltipContent />} />
                    <Bar dataKey="value" fill="#2563eb" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </ChartContainer>
            ) : (
              <div className="flex h-[250px] items-center justify-center">
                <p className="text-sm text-muted-foreground">暂无品牌数据</p>
              </div>
            )}
          </CardContent>
        </Card>

        {/* 季节分布 */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">季节分布</CardTitle>
          </CardHeader>
          <CardContent>
            <ChartContainer
              config={{
                value: { label: "数量" }
              }}
              className="h-[250px]"
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={seasonData} margin={{ top: 20, right: 20, bottom: 20, left: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                  <YAxis />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                    {seasonData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.fill} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </ChartContainer>
          </CardContent>
        </Card>
      </div>

      {/* 穿着频率分布 */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">穿着频率分布</CardTitle>
        </CardHeader>
        <CardContent>
          <ChartContainer
            config={{
              value: { label: "衣物数量", color: "#16a34a" }
            }}
            className="h-[200px]"
          >
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={wearFrequencyData} margin={{ top: 20, right: 20, bottom: 20, left: 20 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis />
                <ChartTooltip content={<ChartTooltipContent />} />
                <Bar dataKey="value" fill="#16a34a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </ChartContainer>
        </CardContent>
      </Card>

      {/* 穿着排行榜 */}
      <div className="grid gap-6 md:grid-cols-2">
        {/* 最常穿 */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">最常穿的衣物</CardTitle>
          </CardHeader>
          <CardContent>
            {mostWorn.length > 0 ? (
              <div className="space-y-3">
                {mostWorn.map((item, index) => (
                  <div key={item.id} className="flex items-center gap-3">
                    <div className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-primary-foreground text-xs font-bold">
                      {index + 1}
                    </div>
                    <div className="h-10 w-10 rounded-lg overflow-hidden bg-secondary shrink-0">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={item.image}
                        alt={item.name}
                        className="w-full h-full object-contain"
                      />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-foreground truncate">{item.name}</p>
                      <p className="text-xs text-muted-foreground">{item.brand}</p>
                    </div>
                    <span className="text-sm font-semibold text-foreground tabular-nums">
                      {item.wearCount}次
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground text-center py-8">暂无数据</p>
            )}
          </CardContent>
        </Card>

        {/* 从未穿过 */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">从未穿过的衣物</CardTitle>
          </CardHeader>
          <CardContent>
            {leastWorn.length > 0 ? (
              <div className="space-y-3">
                {leastWorn.map((item) => (
                  <div key={item.id} className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-lg overflow-hidden bg-secondary shrink-0">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={item.image}
                        alt={item.name}
                        className="w-full h-full object-contain"
                      />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-foreground truncate">{item.name}</p>
                      <p className="text-xs text-muted-foreground">{item.brand}</p>
                    </div>
                    <span className="text-xs text-muted-foreground">
                      添加于 {new Date(item.addedDate).toLocaleDateString("zh-CN")}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground text-center py-8">
                太棒了！所有衣物都穿过了
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

"use client"

import { useState, useMemo } from "react"
import { Sparkles, Sun, Cloud, Snowflake, Thermometer, RefreshCw, Heart, Briefcase, PartyPopper, Dumbbell, Users } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type { ClothingItem, Occasion, Weather, Outfit } from "@/lib/wardrobe-data"
import { occasions, weathers, colorMatchRules } from "@/lib/wardrobe-data"

interface OutfitRecommendationProps {
  items: ClothingItem[]
  onSaveOutfit?: (outfit: Outfit) => void
}

const occasionIcons: Record<Occasion, React.ComponentType<{ className?: string }>> = {
  casual: Users,
  work: Briefcase,
  formal: Sparkles,
  sport: Dumbbell,
  date: Heart,
  party: PartyPopper,
}

const weatherIcons: Record<Weather, React.ComponentType<{ className?: string }>> = {
  hot: Sun,
  warm: Thermometer,
  cool: Cloud,
  cold: Snowflake,
}

export function OutfitRecommendation({ items, onSaveOutfit }: OutfitRecommendationProps) {
  const [selectedOccasion, setSelectedOccasion] = useState<Occasion>("casual")
  const [selectedWeather, setSelectedWeather] = useState<Weather>("warm")
  const [refreshKey, setRefreshKey] = useState(0)

  const recommendedOutfit = useMemo(() => {
    if (items.length === 0) return null

    // 根据天气筛选适合的季节
    const seasonMap: Record<Weather, string[]> = {
      hot: ["夏季", "春季"],
      warm: ["春季", "秋季", "夏季"],
      cool: ["秋季", "春季"],
      cold: ["冬季", "秋季"],
    }

    const suitableSeasons = seasonMap[selectedWeather]

    // 筛选符合季节的衣物
    const seasonalItems = items.filter(item =>
      item.season.some(s => suitableSeasons.includes(s)) || item.season.includes("四季")
    )

    // 按类别分组
    const tops = seasonalItems.filter(i => i.category === "tops")
    const bottoms = seasonalItems.filter(i => i.category === "bottoms")
    const outerwear = seasonalItems.filter(i => i.category === "outerwear")
    const dresses = seasonalItems.filter(i => i.category === "dresses")
    const shoes = seasonalItems.filter(i => i.category === "shoes")
    const accessories = seasonalItems.filter(i => i.category === "accessories")

    // 随机选择基础单品
    const randomPick = <T,>(arr: T[]): T | null => {
      if (arr.length === 0) return null
      return arr[Math.floor(Math.random() * arr.length)]
    }

    // 根据颜色搭配选择
    const pickMatchingItem = <T extends ClothingItem>(arr: T[], baseColor: string): T | null => {
      if (arr.length === 0) return null
      const matchingColors = colorMatchRules[baseColor] || []
      const matchingItems = arr.filter(item => matchingColors.includes(item.color))
      if (matchingItems.length > 0) {
        return randomPick(matchingItems)
      }
      return randomPick(arr)
    }

    // 构建搭配
    const outfit: ClothingItem[] = []

    // 选择主要单品
    if (selectedOccasion === "formal" || selectedOccasion === "date") {
      // 正式或约会场合优先选择裙装
      const dress = randomPick(dresses)
      if (dress) {
        outfit.push(dress)
      } else {
        const top = randomPick(tops)
        if (top) {
          outfit.push(top)
          const bottom = pickMatchingItem(bottoms, top.color)
          if (bottom) outfit.push(bottom)
        }
      }
    } else {
      // 其他场合选择上下装
      const top = randomPick(tops)
      if (top) {
        outfit.push(top)
        const bottom = pickMatchingItem(bottoms, top.color)
        if (bottom) outfit.push(bottom)
      }
    }

    // 冷天添加外套
    if (selectedWeather === "cool" || selectedWeather === "cold") {
      const baseColor = outfit[0]?.color || "黑色"
      const outer = pickMatchingItem(outerwear, baseColor)
      if (outer) outfit.push(outer)
    }

    // 添加鞋子
    const baseColor = outfit[0]?.color || "黑色"
    const shoe = pickMatchingItem(shoes, baseColor)
    if (shoe) outfit.push(shoe)

    // 添加配饰
    const accessory = randomPick(accessories)
    if (accessory) outfit.push(accessory)

    return outfit
  }, [items, selectedOccasion, selectedWeather, refreshKey])

  const handleRefresh = () => {
    setRefreshKey(prev => prev + 1)
  }

  const handleSaveOutfit = () => {
    if (!recommendedOutfit || recommendedOutfit.length === 0 || !onSaveOutfit) return

    const newOutfit: Outfit = {
      id: `outfit-${Date.now()}`,
      name: `${occasions.find(o => o.id === selectedOccasion)?.label}搭配`,
      items: recommendedOutfit.map(item => item.id),
      occasion: selectedOccasion,
      weather: selectedWeather,
      favorite: false,
      createdAt: new Date().toISOString(),
      wearCount: 0,
    }

    onSaveOutfit(newOutfit)
  }

  if (items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-12 text-center">
        <Sparkles className="h-12 w-12 text-muted-foreground mb-4" />
        <p className="text-muted-foreground">添加一些衣物后，我们将为您推荐搭配</p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* 场合选择 */}
      <div className="space-y-3">
        <h3 className="text-sm font-medium text-foreground">选择场合</h3>
        <div className="flex flex-wrap gap-2">
          {occasions.map((occasion) => {
            const Icon = occasionIcons[occasion.id]
            return (
              <Button
                key={occasion.id}
                variant={selectedOccasion === occasion.id ? "default" : "outline"}
                size="sm"
                onClick={() => setSelectedOccasion(occasion.id)}
                className="gap-2"
              >
                <Icon className="h-4 w-4" />
                {occasion.label}
              </Button>
            )
          })}
        </div>
      </div>

      {/* 天气选择 */}
      <div className="space-y-3">
        <h3 className="text-sm font-medium text-foreground">选择天气</h3>
        <div className="flex flex-wrap gap-2">
          {weathers.map((weather) => {
            const Icon = weatherIcons[weather.id]
            return (
              <Button
                key={weather.id}
                variant={selectedWeather === weather.id ? "default" : "outline"}
                size="sm"
                onClick={() => setSelectedWeather(weather.id)}
                className="gap-2"
              >
                <Icon className="h-4 w-4" />
                <span>{weather.label}</span>
                <span className="text-xs text-muted-foreground">({weather.tempRange})</span>
              </Button>
            )
          })}
        </div>
      </div>

      {/* 推荐结果 */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-foreground">推荐搭配</h3>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={handleRefresh}>
              <RefreshCw className="h-4 w-4 mr-2" />
              换一套
            </Button>
            {onSaveOutfit && recommendedOutfit && recommendedOutfit.length > 0 && (
              <Button size="sm" onClick={handleSaveOutfit}>
                <Heart className="h-4 w-4 mr-2" />
                保存搭配
              </Button>
            )}
          </div>
        </div>

        {recommendedOutfit && recommendedOutfit.length > 0 ? (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
            {recommendedOutfit.map((item) => (
              <div
                key={item.id}
                className="relative overflow-hidden rounded-xl bg-card border border-border"
              >
                <div className="aspect-square overflow-hidden bg-secondary">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={item.image}
                    alt={item.name}
                    className="w-full h-full object-contain"
                  />
                </div>
                <div className="p-3">
                  <h4 className="text-sm font-medium text-foreground truncate">{item.name}</h4>
                  <div className="mt-1 flex items-center gap-2">
                    <Badge variant="secondary" className="text-xs">
                      {item.color}
                    </Badge>
                    <span className="text-xs text-muted-foreground">{item.brand}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center py-8 text-center rounded-xl bg-secondary/50">
            <p className="text-muted-foreground">
              暂无合适的搭配，试试调整场合或天气条件
            </p>
          </div>
        )}
      </div>
    </div>
  )
}

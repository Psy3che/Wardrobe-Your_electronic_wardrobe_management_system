"use client"

import { useState, useMemo } from "react"
import { Heart, Trash2, Calendar, MoreHorizontal, Layers, Sun, Cloud, Snowflake, Thermometer } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { cn } from "@/lib/utils"
import type { ClothingItem, Outfit, Weather } from "@/lib/wardrobe-data"
import { occasions, weathers } from "@/lib/wardrobe-data"

interface OutfitCollectionProps {
  outfits: Outfit[]
  items: ClothingItem[]
  onToggleFavorite: (outfitId: string) => void
  onDeleteOutfit: (outfitId: string) => void
  onWearOutfit?: (outfitId: string) => void
}

const weatherIcons: Record<Weather, React.ComponentType<{ className?: string }>> = {
  hot: Sun,
  warm: Thermometer,
  cool: Cloud,
  cold: Snowflake,
}

export function OutfitCollection({
  outfits,
  items,
  onToggleFavorite,
  onDeleteOutfit,
  onWearOutfit,
}: OutfitCollectionProps) {
  const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null)
  const [filter, setFilter] = useState<"all" | "favorites">("all")

  // 获取搭配中的衣物详情
  const getOutfitItems = (outfit: Outfit): ClothingItem[] => {
    return outfit.items
      .map(itemId => items.find(i => i.id === itemId))
      .filter((item): item is ClothingItem => item !== undefined)
  }

  const filteredOutfits = useMemo(() => {
    if (filter === "favorites") {
      return outfits.filter(o => o.favorite)
    }
    return outfits
  }, [outfits, filter])

  const handleDelete = (outfitId: string) => {
    onDeleteOutfit(outfitId)
    setDeleteConfirmId(null)
  }

  const formatDate = (dateStr: string): string => {
    const date = new Date(dateStr)
    return date.toLocaleDateString("zh-CN", {
      month: "short",
      day: "numeric",
    })
  }

  if (outfits.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-16 text-center">
        <Layers className="h-12 w-12 text-muted-foreground mb-4" />
        <h3 className="text-lg font-medium text-foreground mb-2">暂无保存的搭配</h3>
        <p className="text-sm text-muted-foreground max-w-sm">
          在"自由搭配"页面创建并保存您喜欢的搭配组合
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* 筛选按钮 */}
      <div className="flex gap-2">
        <Button
          variant={filter === "all" ? "default" : "outline"}
          size="sm"
          onClick={() => setFilter("all")}
        >
          全部搭配
          <Badge variant="secondary" className="ml-2">
            {outfits.length}
          </Badge>
        </Button>
        <Button
          variant={filter === "favorites" ? "default" : "outline"}
          size="sm"
          onClick={() => setFilter("favorites")}
        >
          <Heart className="h-4 w-4 mr-1" />
          收藏
          <Badge variant="secondary" className="ml-2">
            {outfits.filter(o => o.favorite).length}
          </Badge>
        </Button>
      </div>

      {/* 搭配列表 */}
      {filteredOutfits.length === 0 ? (
        <div className="text-center py-12">
          <p className="text-muted-foreground">没有找到相关搭配</p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredOutfits.map((outfit) => {
            const outfitItems = getOutfitItems(outfit)
            const occasionInfo = outfit.occasion
              ? occasions.find(o => o.id === outfit.occasion)
              : null
            const weatherInfo = outfit.weather
              ? weathers.find(w => w.id === outfit.weather)
              : null
            const WeatherIcon = outfit.weather ? weatherIcons[outfit.weather] : null

            return (
              <div
                key={outfit.id}
                className="group relative overflow-hidden rounded-xl border border-border bg-card transition-shadow hover:shadow-lg"
              >
                {/* 预览图片网格 */}
                <div className="relative aspect-[4/3] bg-secondary p-3">
                  <div className={cn(
                    "grid h-full gap-1.5",
                    outfitItems.length === 1 && "grid-cols-1",
                    outfitItems.length === 2 && "grid-cols-2",
                    outfitItems.length === 3 && "grid-cols-2 grid-rows-2",
                    outfitItems.length >= 4 && "grid-cols-2 grid-rows-2"
                  )}>
                    {outfitItems.slice(0, 4).map((item, index) => (
                      <div
                        key={item.id}
                        className={cn(
                          "overflow-hidden rounded-lg bg-background",
                          outfitItems.length === 3 && index === 0 && "row-span-2"
                        )}
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={item.image}
                          alt={item.name}
                          className="w-full h-full object-contain"
                        />
                      </div>
                    ))}
                    {outfitItems.length > 4 && (
                      <div className="absolute bottom-4 right-4 flex h-8 w-8 items-center justify-center rounded-full bg-foreground/80 text-background text-sm font-medium">
                        +{outfitItems.length - 4}
                      </div>
                    )}
                  </div>

                  {/* 收藏按钮 */}
                  <button
                    onClick={() => onToggleFavorite(outfit.id)}
                    className={cn(
                      "absolute right-3 top-3 flex h-8 w-8 items-center justify-center rounded-full transition-all",
                      outfit.favorite
                        ? "bg-accent text-accent-foreground shadow-md"
                        : "bg-background/80 text-muted-foreground backdrop-blur-sm hover:bg-background"
                    )}
                  >
                    <Heart className={cn("h-4 w-4", outfit.favorite && "fill-current")} />
                  </button>

                  {/* 更多操作 */}
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <button className="absolute left-3 top-3 flex h-8 w-8 items-center justify-center rounded-full bg-background/80 text-muted-foreground backdrop-blur-sm opacity-0 group-hover:opacity-100 transition-opacity hover:bg-background">
                        <MoreHorizontal className="h-4 w-4" />
                      </button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="start">
                      {onWearOutfit && (
                        <DropdownMenuItem onClick={() => onWearOutfit(outfit.id)}>
                          记录穿着
                        </DropdownMenuItem>
                      )}
                      <DropdownMenuItem
                        className="text-destructive"
                        onClick={() => setDeleteConfirmId(outfit.id)}
                      >
                        删除搭配
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>

                {/* 搭配信息 */}
                <div className="p-4">
                  <h3 className="font-medium text-foreground truncate">{outfit.name}</h3>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    {occasionInfo && (
                      <Badge variant="secondary" className="text-xs">
                        {occasionInfo.label}
                      </Badge>
                    )}
                    {weatherInfo && WeatherIcon && (
                      <Badge variant="outline" className="text-xs gap-1">
                        <WeatherIcon className="h-3 w-3" />
                        {weatherInfo.label}
                      </Badge>
                    )}
                  </div>
                  <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
                    <span className="flex items-center gap-1">
                      <Layers className="h-3 w-3" />
                      {outfitItems.length} 件单品
                    </span>
                    <span className="flex items-center gap-1">
                      <Calendar className="h-3 w-3" />
                      {formatDate(outfit.createdAt)}
                    </span>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* 删除确认对话框 */}
      <AlertDialog open={!!deleteConfirmId} onOpenChange={() => setDeleteConfirmId(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>确定要删除这套搭配吗？</AlertDialogTitle>
            <AlertDialogDescription>
              删除后无法恢复，但不会影响衣橱中的衣物。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => deleteConfirmId && handleDelete(deleteConfirmId)}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

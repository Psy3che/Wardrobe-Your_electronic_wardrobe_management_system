"use client"

import { useState, useMemo } from "react"
import { X, Plus, Save, Trash2, ChevronDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible"
import { ScrollArea } from "@/components/ui/scroll-area"
import { cn } from "@/lib/utils"
import type { ClothingItem, Outfit, Occasion, Weather, Category } from "@/lib/wardrobe-data"
import { categories, occasions, weathers } from "@/lib/wardrobe-data"

interface OutfitBuilderProps {
  items: ClothingItem[]
  onSaveOutfit: (outfit: Outfit) => void
}

const categoryOrder: Category[] = ["outerwear", "tops", "bottoms", "dresses", "shoes", "bags", "accessories"]

export function OutfitBuilder({ items, onSaveOutfit }: OutfitBuilderProps) {
  const [selectedItems, setSelectedItems] = useState<ClothingItem[]>([])
  const [outfitName, setOutfitName] = useState("")
  const [occasion, setOccasion] = useState<Occasion | "">("")
  const [weather, setWeather] = useState<Weather | "">("")
  const [saveDialogOpen, setSaveDialogOpen] = useState(false)
  const [expandedCategories, setExpandedCategories] = useState<Set<Category>>(
    new Set(["tops", "bottoms"])
  )

  // 按分类整理衣物
  const itemsByCategory = useMemo(() => {
    const grouped: Record<Category, ClothingItem[]> = {
      all: [],
      tops: [],
      bottoms: [],
      outerwear: [],
      dresses: [],
      shoes: [],
      bags: [],
      accessories: [],
    }

    items.forEach(item => {
      if (item.category in grouped) {
        grouped[item.category].push(item)
      }
    })

    return grouped
  }, [items])

  const toggleCategory = (category: Category) => {
    setExpandedCategories(prev => {
      const next = new Set(prev)
      if (next.has(category)) {
        next.delete(category)
      } else {
        next.add(category)
      }
      return next
    })
  }

  const addItem = (item: ClothingItem) => {
    if (!selectedItems.find(i => i.id === item.id)) {
      setSelectedItems(prev => [...prev, item])
    }
  }

  const removeItem = (itemId: string) => {
    setSelectedItems(prev => prev.filter(i => i.id !== itemId))
  }

  const clearAll = () => {
    setSelectedItems([])
  }

  const handleSave = () => {
    if (selectedItems.length === 0) return

    const newOutfit: Outfit = {
      id: `outfit-${Date.now()}`,
      name: outfitName || `搭配 ${new Date().toLocaleDateString("zh-CN")}`,
      items: selectedItems.map(item => item.id),
      occasion: occasion || undefined,
      weather: weather || undefined,
      favorite: false,
      createdAt: new Date().toISOString(),
      wearCount: 0,
    }

    onSaveOutfit(newOutfit)
    setSelectedItems([])
    setOutfitName("")
    setOccasion("")
    setWeather("")
    setSaveDialogOpen(false)
  }

  // 按照分类顺序排列选中的衣物
  const sortedSelectedItems = useMemo(() => {
    return [...selectedItems].sort((a, b) => {
      const indexA = categoryOrder.indexOf(a.category as Category)
      const indexB = categoryOrder.indexOf(b.category as Category)
      return indexA - indexB
    })
  }, [selectedItems])

  return (
    <div className="flex flex-col lg:flex-row gap-6">
      {/* 左侧：衣物选择区 */}
      <div className="flex-1 space-y-4">
        <h3 className="text-sm font-medium text-foreground">选择衣物</h3>
        <ScrollArea className="h-[500px] pr-4">
          <div className="space-y-2">
            {categoryOrder.map(categoryId => {
              const categoryItems = itemsByCategory[categoryId]
              if (categoryItems.length === 0) return null

              const categoryInfo = categories.find(c => c.id === categoryId)
              const isExpanded = expandedCategories.has(categoryId)

              return (
                <Collapsible
                  key={categoryId}
                  open={isExpanded}
                  onOpenChange={() => toggleCategory(categoryId)}
                >
                  <CollapsibleTrigger asChild>
                    <button className="flex w-full items-center justify-between rounded-lg bg-secondary/50 px-4 py-3 text-left hover:bg-secondary transition-colors">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-foreground">
                          {categoryInfo?.label || categoryId}
                        </span>
                        <Badge variant="secondary" className="text-xs">
                          {categoryItems.length}
                        </Badge>
                      </div>
                      <ChevronDown
                        className={cn(
                          "h-4 w-4 text-muted-foreground transition-transform",
                          isExpanded && "rotate-180"
                        )}
                      />
                    </button>
                  </CollapsibleTrigger>
                  <CollapsibleContent>
                    <div className="grid grid-cols-3 gap-2 p-2 md:grid-cols-4">
                      {categoryItems.map(item => {
                        const isSelected = selectedItems.some(i => i.id === item.id)
                        return (
                          <button
                            key={item.id}
                            onClick={() => isSelected ? removeItem(item.id) : addItem(item)}
                            className={cn(
                              "relative overflow-hidden rounded-lg border-2 transition-all",
                              isSelected
                                ? "border-primary ring-2 ring-primary/20"
                                : "border-transparent hover:border-border"
                            )}
                          >
                            <div className="aspect-square overflow-hidden bg-secondary">
                              {/* eslint-disable-next-line @next/next/no-img-element */}
                              <img
                                src={item.image}
                                alt={item.name}
                                className="w-full h-full object-contain"
                              />
                            </div>
                            {isSelected && (
                              <div className="absolute top-1 right-1 flex h-5 w-5 items-center justify-center rounded-full bg-primary text-primary-foreground">
                                <span className="text-xs font-bold">
                                  {selectedItems.findIndex(i => i.id === item.id) + 1}
                                </span>
                              </div>
                            )}
                            <div className="p-1.5">
                              <p className="text-xs text-foreground truncate">{item.name}</p>
                            </div>
                          </button>
                        )
                      })}
                    </div>
                  </CollapsibleContent>
                </Collapsible>
              )
            })}
          </div>
        </ScrollArea>
      </div>

      {/* 右侧：搭配预览区 */}
      <div className="lg:w-80 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-foreground">搭配预览</h3>
          {selectedItems.length > 0 && (
            <Button variant="ghost" size="sm" onClick={clearAll}>
              <Trash2 className="h-4 w-4 mr-1" />
              清空
            </Button>
          )}
        </div>

        <div className="rounded-xl border border-border bg-card p-4 min-h-[400px]">
          {selectedItems.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full text-center py-12">
              <Plus className="h-10 w-10 text-muted-foreground mb-3" />
              <p className="text-sm text-muted-foreground">
                点击左侧衣物添加到搭配
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {/* 预览展示 - 垂直排列 */}
              <div className="flex flex-col gap-3">
                {sortedSelectedItems.map(item => (
                  <div
                    key={item.id}
                    className="relative group flex items-center gap-3 rounded-lg bg-secondary/50 p-2"
                  >
                    <div className="w-16 h-16 rounded-lg overflow-hidden bg-secondary shrink-0">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={item.image}
                        alt={item.name}
                        className="w-full h-full object-contain"
                      />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-foreground truncate">
                        {item.name}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {categories.find(c => c.id === item.category)?.label} | {item.color}
                      </p>
                    </div>
                    <button
                      onClick={() => removeItem(item.id)}
                      className="opacity-0 group-hover:opacity-100 flex h-6 w-6 items-center justify-center rounded-full bg-destructive/10 text-destructive hover:bg-destructive/20 transition-opacity"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>

              {/* 保存按钮 */}
              <Dialog open={saveDialogOpen} onOpenChange={setSaveDialogOpen}>
                <DialogTrigger asChild>
                  <Button className="w-full mt-4">
                    <Save className="h-4 w-4 mr-2" />
                    保存搭配
                  </Button>
                </DialogTrigger>
                <DialogContent>
                  <DialogHeader>
                    <DialogTitle>保存搭配</DialogTitle>
                  </DialogHeader>
                  <div className="space-y-4 py-4">
                    <div className="space-y-2">
                      <Label htmlFor="outfit-name">搭配名称</Label>
                      <Input
                        id="outfit-name"
                        placeholder="为这套搭配起个名字"
                        value={outfitName}
                        onChange={(e) => setOutfitName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label>适合场合</Label>
                      <Select value={occasion} onValueChange={(v) => setOccasion(v as Occasion)}>
                        <SelectTrigger>
                          <SelectValue placeholder="选择场合（可选）" />
                        </SelectTrigger>
                        <SelectContent>
                          {occasions.map(o => (
                            <SelectItem key={o.id} value={o.id}>
                              {o.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-2">
                      <Label>适合天气</Label>
                      <Select value={weather} onValueChange={(v) => setWeather(v as Weather)}>
                        <SelectTrigger>
                          <SelectValue placeholder="选择天气（可选）" />
                        </SelectTrigger>
                        <SelectContent>
                          {weathers.map(w => (
                            <SelectItem key={w.id} value={w.id}>
                              {w.label} ({w.tempRange})
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <Button onClick={handleSave} className="w-full">
                      确认保存
                    </Button>
                  </div>
                </DialogContent>
              </Dialog>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

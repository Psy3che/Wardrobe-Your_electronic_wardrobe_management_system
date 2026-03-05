export type Category =
  | "all"
  | "tops"
  | "bottoms"
  | "outerwear"
  | "dresses"
  | "shoes"
  | "bags"
  | "accessories"

export interface ClothingItem {
  id: string
  name: string
  category: Category
  color: string
  brand: string
  season: string[]
  image: string
  favorite: boolean
  wearCount: number
  lastWorn: string
  addedDate: string
}

export const categories: { id: Category; label: string; icon: string }[] = [
  { id: "all", label: "全部", icon: "grid" },
  { id: "tops", label: "上衣", icon: "shirt" },
  { id: "bottoms", label: "裤装", icon: "ruler" },
  { id: "outerwear", label: "外套", icon: "cloud" },
  { id: "dresses", label: "裙装", icon: "sparkles" },
  { id: "shoes", label: "鞋履", icon: "footprints" },
  { id: "bags", label: "包袋", icon: "shopping-bag" },
  { id: "accessories", label: "配饰", icon: "gem" },
]

export const clothingItems: ClothingItem[] = []

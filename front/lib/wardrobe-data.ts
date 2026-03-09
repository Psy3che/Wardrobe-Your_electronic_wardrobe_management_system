export type Category =
  | "all"
  | "tops"
  | "bottoms"
  | "outerwear"
  | "dresses"
  | "shoes"
  | "bags"
  | "accessories"

export type Occasion = "casual" | "work" | "formal" | "sport" | "date" | "party"

export type Weather = "hot" | "warm" | "cool" | "cold"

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

export interface Outfit {
  id: string
  name: string
  items: string[] // ClothingItem IDs
  occasion?: Occasion
  weather?: Weather
  favorite: boolean
  createdAt: string
  wearCount: number
}

export const occasions: { id: Occasion; label: string }[] = [
  { id: "casual", label: "日常休闲" },
  { id: "work", label: "工作通勤" },
  { id: "formal", label: "正式场合" },
  { id: "sport", label: "运动健身" },
  { id: "date", label: "约会聚会" },
  { id: "party", label: "派对活动" },
]

export const weathers: { id: Weather; label: string; tempRange: string }[] = [
  { id: "hot", label: "炎热", tempRange: "30°C+" },
  { id: "warm", label: "温暖", tempRange: "20-30°C" },
  { id: "cool", label: "凉爽", tempRange: "10-20°C" },
  { id: "cold", label: "寒冷", tempRange: "10°C以下" },
]

export const colorPalette: { name: string; hex: string; group: string }[] = [
  { name: "黑色", hex: "#1a1a1a", group: "neutral" },
  { name: "白色", hex: "#ffffff", group: "neutral" },
  { name: "灰色", hex: "#808080", group: "neutral" },
  { name: "米色", hex: "#f5f5dc", group: "neutral" },
  { name: "棕色", hex: "#8b4513", group: "earth" },
  { name: "卡其色", hex: "#c3b091", group: "earth" },
  { name: "红色", hex: "#dc143c", group: "warm" },
  { name: "粉色", hex: "#ffb6c1", group: "warm" },
  { name: "橙色", hex: "#ff8c00", group: "warm" },
  { name: "黄色", hex: "#ffd700", group: "warm" },
  { name: "蓝色", hex: "#4169e1", group: "cool" },
  { name: "藏青色", hex: "#191970", group: "cool" },
  { name: "绿色", hex: "#228b22", group: "cool" },
  { name: "军绿色", hex: "#556b2f", group: "cool" },
]

// 颜色搭配规则
export const colorMatchRules: Record<string, string[]> = {
  "黑色": ["白色", "灰色", "红色", "粉色", "黄色", "米色"],
  "白色": ["黑色", "藏青色", "蓝色", "灰色", "棕色", "红色"],
  "灰色": ["黑色", "白色", "粉色", "蓝色", "红色"],
  "米色": ["黑色", "棕色", "藏青色", "白色", "蓝色"],
  "棕色": ["米色", "白色", "蓝色", "绿色", "卡其色"],
  "卡其色": ["白色", "藏青色", "棕色", "黑色"],
  "红色": ["黑色", "白色", "灰色", "藏青色"],
  "粉色": ["黑色", "白色", "灰色", "藏青色"],
  "橙色": ["白色", "藏青色", "黑色", "米色"],
  "黄色": ["黑色", "藏青色", "白色", "灰色"],
  "蓝色": ["白色", "米色", "灰色", "卡其色"],
  "藏青色": ["白色", "米色", "粉色", "黄色", "卡其色"],
  "绿色": ["白色", "棕色", "米色", "黑色"],
  "军绿色": ["白色", "棕色", "米色", "黑色", "卡其色"],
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

// 模拟数据 - 当后端不可用时使用
export const mockClothingItems: ClothingItem[] = [
  {
    id: "mock-1",
    name: "白色棉质T恤",
    category: "tops",
    color: "白色",
    brand: "UNIQLO",
    season: ["春季", "夏季"],
    image: "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 15,
    lastWorn: "2024-03-01",
    addedDate: "2024-01-15",
  },
  {
    id: "mock-2",
    name: "藏青色西装外套",
    category: "outerwear",
    color: "藏青色",
    brand: "ZARA",
    season: ["春季", "秋季"],
    image: "https://images.unsplash.com/photo-1594938298603-c8148c4dae35?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 8,
    lastWorn: "2024-02-28",
    addedDate: "2024-02-01",
  },
  {
    id: "mock-3",
    name: "黑色修身牛仔裤",
    category: "bottoms",
    color: "黑色",
    brand: "Levi's",
    season: ["全年"],
    image: "https://images.unsplash.com/photo-1542272604-787c3835535d?w=400&h=400&fit=crop",
    favorite: false,
    wearCount: 20,
    lastWorn: "2024-03-02",
    addedDate: "2023-12-01",
  },
  {
    id: "mock-4",
    name: "米色针织毛衣",
    category: "tops",
    color: "米色",
    brand: "H&M",
    season: ["秋季", "冬季"],
    image: "https://images.unsplash.com/photo-1576566588028-4147f3842f27?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 12,
    lastWorn: "2024-02-25",
    addedDate: "2024-01-20",
  },
  {
    id: "mock-5",
    name: "灰色运动卫衣",
    category: "tops",
    color: "灰色",
    brand: "Nike",
    season: ["春季", "秋季"],
    image: "https://images.unsplash.com/photo-1556821840-3a63f95609a7?w=400&h=400&fit=crop",
    favorite: false,
    wearCount: 10,
    lastWorn: "2024-02-20",
    addedDate: "2024-01-10",
  },
  {
    id: "mock-6",
    name: "卡其色休闲裤",
    category: "bottoms",
    color: "卡其色",
    brand: "GAP",
    season: ["春季", "秋季"],
    image: "https://images.unsplash.com/photo-1473966968600-fa801b869a1a?w=400&h=400&fit=crop",
    favorite: false,
    wearCount: 6,
    lastWorn: "2024-02-18",
    addedDate: "2024-02-05",
  },
  {
    id: "mock-7",
    name: "红色格纹衬衫",
    category: "tops",
    color: "红色",
    brand: "无印良品",
    season: ["春季", "秋季"],
    image: "https://images.unsplash.com/photo-1596755094514-f87e34085b2c?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 5,
    lastWorn: "2024-02-15",
    addedDate: "2024-02-10",
  },
  {
    id: "mock-8",
    name: "黑色皮夹克",
    category: "outerwear",
    color: "黑色",
    brand: "ZARA",
    season: ["春季", "秋季"],
    image: "https://images.unsplash.com/photo-1551028719-00167b16eac5?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 7,
    lastWorn: "2024-02-22",
    addedDate: "2024-01-25",
  },
  {
    id: "mock-9",
    name: "蓝色牛仔外套",
    category: "outerwear",
    color: "蓝色",
    brand: "Levi's",
    season: ["春季", "秋季"],
    image: "https://images.unsplash.com/photo-1576995853123-5a10305d93c0?w=400&h=400&fit=crop",
    favorite: false,
    wearCount: 4,
    lastWorn: "2024-02-10",
    addedDate: "2024-02-08",
  },
  {
    id: "mock-10",
    name: "白色帆布鞋",
    category: "shoes",
    color: "白色",
    brand: "Converse",
    season: ["全年"],
    image: "https://images.unsplash.com/photo-1525966222134-fcfa99b8ae77?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 25,
    lastWorn: "2024-03-02",
    addedDate: "2023-10-15",
  },
  {
    id: "mock-11",
    name: "黑色连衣裙",
    category: "dresses",
    color: "黑色",
    brand: "COS",
    season: ["春季", "夏季", "秋季"],
    image: "https://images.unsplash.com/photo-1595777457583-95e059d581b8?w=400&h=400&fit=crop",
    favorite: true,
    wearCount: 3,
    lastWorn: "2024-02-14",
    addedDate: "2024-02-12",
  },
  {
    id: "mock-12",
    name: "棕色皮带",
    category: "accessories",
    color: "棕色",
    brand: "Coach",
    season: ["全年"],
    image: "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?w=400&h=400&fit=crop",
    favorite: false,
    wearCount: 18,
    lastWorn: "2024-03-01",
    addedDate: "2023-11-20",
  },
]

export const clothingItems: ClothingItem[] = []

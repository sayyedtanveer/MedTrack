/**
 * Chat Memory Manager
 * Handles automatic cleanup, DB optimization, and memory limits
 */

export interface ChatMessage {
  id: number
  source: "user" | "assistant"
  text: string
  timestamp: number
  size: number  // bytes
}

export interface MemoryStats {
  totalMessages: number
  totalSizeBytes: number
  oldestMessageAge: number  // milliseconds
  shouldCleanup: boolean
  lastCleanupTime: number   // timestamp of last cleanup
}

/**
 * Memory limits and thresholds
 */
export const MEMORY_LIMITS = {
  MAX_MESSAGES: 50,                    // Keep last 50 messages
  MAX_SIZE_BYTES: 500 * 1024,         // 500KB total conversation
  MAX_AGE_MS: 30 * 60 * 1000,         // 30 minutes
  CLEANUP_THRESHOLD: 40,               // Cleanup when reaching 40 messages
  MIN_MESSAGES_TO_KEEP: 20,           // Always keep at least last 20
  AUTO_CLEANUP_INTERVAL: 5 * 60 * 1000, // Check every 5 minutes
}

export class ChatMemoryManager {
  private messages: ChatMessage[] = []
  private cleanupTimer: number | null = null
  private lastCleanup: number = Date.now()

  constructor() {
    this.startAutoCleanup()
  }

  /**
   * Add message to memory
   */
  add(message: Omit<ChatMessage, "timestamp" | "size">): ChatMessage {
    const fullMessage: ChatMessage = {
      ...message,
      timestamp: Date.now(),
      size: this.calculateSize(message.text),
    }

    this.messages.push(fullMessage)

    // Check if cleanup needed
    if (this.shouldCleanup()) {
      this.cleanup()
    }

    return fullMessage
  }

  /**
   * Get all messages
   */
  getAll(): ChatMessage[] {
    return this.messages
  }

  /**
   * Get memory statistics
   */
  getStats(): MemoryStats {
    const totalSize = this.messages.reduce((sum, m) => sum + m.size, 0)
    const oldestMessage = this.messages[0]
    const oldestAge = oldestMessage ? Date.now() - oldestMessage.timestamp : 0

    // Calculate shouldCleanup directly to avoid infinite recursion
    const shouldCleanup = (
      this.messages.length >= MEMORY_LIMITS.CLEANUP_THRESHOLD ||
      totalSize >= MEMORY_LIMITS.MAX_SIZE_BYTES ||
      oldestAge >= MEMORY_LIMITS.MAX_AGE_MS
    )

    return {
      totalMessages: this.messages.length,
      totalSizeBytes: totalSize,
      oldestMessageAge: oldestAge,
      shouldCleanup,
      lastCleanupTime: this.lastCleanup,
    }
  }

  /**
   * Check if cleanup is needed
   */
  private shouldCleanup(): boolean {
    // Calculate directly without calling getStats() to avoid infinite recursion
    const totalSize = this.messages.reduce((sum, m) => sum + m.size, 0)
    const oldestMessage = this.messages[0]
    const oldestAge = oldestMessage ? Date.now() - oldestMessage.timestamp : 0

    return (
      this.messages.length >= MEMORY_LIMITS.CLEANUP_THRESHOLD ||
      totalSize >= MEMORY_LIMITS.MAX_SIZE_BYTES ||
      oldestAge >= MEMORY_LIMITS.MAX_AGE_MS
    )
  }

  /**
   * Cleanup old messages
   */
  cleanup(force: boolean = false): number {
    const beforeCount = this.messages.length

    if (!force && !this.shouldCleanup()) {
      return 0  // No cleanup needed
    }

    // Strategy 1: Keep only recent messages
    if (this.messages.length > MEMORY_LIMITS.MAX_MESSAGES) {
      this.messages = this.messages.slice(-MEMORY_LIMITS.MIN_MESSAGES_TO_KEEP)
    }

    // Strategy 2: Remove old messages
    const cutoffTime = Date.now() - MEMORY_LIMITS.MAX_AGE_MS
    this.messages = this.messages.filter(m => m.timestamp >= cutoffTime)

    // Strategy 3: Ensure we always keep minimum
    if (this.messages.length < MEMORY_LIMITS.MIN_MESSAGES_TO_KEEP) {
      // Don't delete if below minimum (unless force)
      if (!force) {
        // Restore from backup if needed (not implemented for now)
      }
    }

    // Strategy 4: Size-based cleanup
    const stats = this.getStats()
    if (stats.totalSizeBytes > MEMORY_LIMITS.MAX_SIZE_BYTES) {
      // Remove oldest until size is acceptable
      while (
        stats.totalSizeBytes > MEMORY_LIMITS.MAX_SIZE_BYTES * 0.8 &&
        this.messages.length > MEMORY_LIMITS.MIN_MESSAGES_TO_KEEP
      ) {
        this.messages.shift()  // Remove oldest
      }
    }

    this.lastCleanup = Date.now()
    const removedCount = beforeCount - this.messages.length

    console.log(`[ChatMemory] Cleaned up ${removedCount} messages. Remaining: ${this.messages.length}`)

    return removedCount
  }

  /**
   * Clear all messages
   */
  clear(): number {
    const count = this.messages.length
    this.messages = []
    this.lastCleanup = Date.now()
    console.log(`[ChatMemory] Cleared all ${count} messages`)
    return count
  }

  /**
   * Start automatic cleanup timer
   */
  private startAutoCleanup(): void {
    if (this.cleanupTimer) {
      window.clearInterval(this.cleanupTimer)
    }

    this.cleanupTimer = window.setInterval(() => {
      this.cleanup()
    }, MEMORY_LIMITS.AUTO_CLEANUP_INTERVAL)
  }

  /**
   * Stop automatic cleanup
   */
  stopAutoCleanup(): void {
    if (this.cleanupTimer) {
      window.clearInterval(this.cleanupTimer)
      this.cleanupTimer = null
    }
  }

  /**
   * Calculate message size in bytes
   */
  private calculateSize(text: string): number {
    // UTF-8 string size calculation
    return new Blob([text]).size
  }

  /**
   * Export conversation (for debugging or backup)
   */
  export(): string {
    return JSON.stringify({
      messages: this.messages,
      stats: this.getStats(),
      exportedAt: new Date().toISOString(),
    }, null, 2)
  }

  /**
   * Destroy manager (cleanup resources)
   */
  destroy(): void {
    this.stopAutoCleanup()
    this.clear()
  }
}

/**
 * Singleton instance
 */
export const chatMemory = new ChatMemoryManager()

/**
 * React hook for memory stats
 */
export function useMemoryStats(): MemoryStats {
  return chatMemory.getStats()
}

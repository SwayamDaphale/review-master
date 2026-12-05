import type {
  CaptureDetail,
  CaptureSummary,
  ChatConversationDetail,
  ChatConversationSummary,
  ChatSendResponse,
  ComparisonResult,
  ComparisonVerdict,
  ExtractedSmartphone,
  MatchResult,
  PriceHistory,
  ProductDetail,
  ProductSummary,
  VariantView,
  Category,
  CatalogSearchResult,
  CatalogProductDetail,
} from '../types/api';
import type { ParsedIdentifier } from '../lib/identifiers';

/**
 * The contract the UI depends on. It follows docs/api/openapi.yaml.
 * `mockApi` implements demo fixtures. `httpClient` communicates with FastAPI /api/v1.
 */
export interface ApiClient {
  listProducts(category?: Category): Promise<ProductSummary[]>;
  searchProducts(query: string, category?: Category): Promise<ProductSummary[]>;
  lookupIdentifier(parsed: ParsedIdentifier): Promise<MatchResult>;
  getProduct(productId: string): Promise<ProductDetail>;
  getVariantView(variantId: string): Promise<VariantView>;
  getPriceHistory(variantId: string): Promise<PriceHistory>;
  getSummaries(variantIds: string[]): Promise<ProductSummary[]>;
  compare(variantIds: string[], sessionId?: string): Promise<ComparisonResult>;
  getComparisonVerdict?(
    sessionId: string,
    options?: { use_case?: string; priorities?: string[] },
  ): Promise<ComparisonVerdict>;

  // Phase 4 Ask AI
  listChatConversations?(): Promise<ChatConversationSummary[]>;
  getChatConversation?(conversationId: string): Promise<ChatConversationDetail>;
  sendChatMessage?(payload: {
    conversation_id?: string;
    message: string;
    mode: 'discovery' | 'comparison';
    comparison_session_id?: string;
  }): Promise<ChatSendResponse>;
  deleteChatConversation?(conversationId: string): Promise<void>;
  searchDiscovery?(query: string): Promise<{
    status: string;
    shortlist: Array<{
      candidate_id: string;
      rank: number;
      product_name: string;
      variant_label?: string | null;
      observed_price?: number | null;
      currency?: string | null;
      price_status: string;
      source_url: string;
      why_it_fits: string;
      tradeoff_or_missing?: string | null;
      caveats?: string[];
    }>;
    excluded_count?: number;
    exclusion_reasons?: string[];
    message?: string | null;
  }>;

  // Temporary shopper captures
  listMyCaptures?(): Promise<CaptureSummary[]>;
  getCaptureDetail?(captureId: string): Promise<CaptureDetail>;
  retryCapture?(captureId: string): Promise<CaptureDetail>;
  compareCaptures?(captureIds: string[], sessionId?: string): Promise<ComparisonResult>;
  matchExtracted(extracted: ExtractedSmartphone): Promise<MatchResult>;
  submitExtraction?(payload: unknown): Promise<unknown>;

  // Catalog-specific endpoints (Phase B2)
  getCatalogProducts(params?: {
    q?: string;
    category?: Category;
    limit?: number;
    cursor?: string;
  }): Promise<CatalogSearchResult>;
  getCatalogProductDetail(productId: string): Promise<CatalogProductDetail>;

  // B10 Recommendations
  parseRequirements?(query: string, categoryHint?: string): Promise<unknown>;
  generateRecommendations?(payload: unknown): Promise<unknown>;

  // B11 Secure Import-Code Handoff
  createImportToken?(payload: {
    job_id?: string;
    listing_id?: string;
    context_data?: Record<string, unknown>;
  }): Promise<{ import_code: string; expires_at: string }>;
  consumeImportToken?(importCode: string): Promise<{
    status: string;
    job_id?: string;
    listing_id?: string;
    context?: string;
    job_status?: string;
    payload?: unknown;
    consumed_at: string;
  }>;
}

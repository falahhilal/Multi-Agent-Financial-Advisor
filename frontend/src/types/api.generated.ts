export interface paths {
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Create a portfolio recommendation run
         * @description Execute the configured pipeline and return its complete run record.
         *
         *     This is deliberately a synchronous route: FastAPI runs regular ``def``
         *     endpoints in its worker threadpool, keeping the event loop free while
         *     the agents perform blocking model and data operations.
         */
        post: operations["create_run_api_v1_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * AllocationLine
         * @description Allocation assigned to one stock or cash.
         */
        AllocationLine: {
            /** Ticker */
            ticker: string;
            /** Sector */
            sector?: ("Commercial Banks" | "Oil & Gas Exploration" | "Cement" | "Fertilizer" | "Technology & Communication" | "Textile") | null;
            /** Weight Pct */
            weight_pct: string;
            /** Amount Pkr */
            amount_pkr: string;
            /** Rationale */
            rationale: string;
        };
        /**
         * AuditTrailEntry
         * @description One immutable, attributable portfolio audit entry.
         */
        AuditTrailEntry: {
            /** Sequence */
            sequence: number;
            /**
             * Timestamp
             * Format: date-time
             */
            timestamp: string;
            /**
             * Actor
             * @enum {string}
             */
            actor: "risk_profiler" | "macro" | "sector" | "debate_facilitator" | "quant" | "portfolio_constructor";
            /** Step */
            step: string;
            /** Explanation */
            explanation: string;
            /** Source Citation Ids */
            source_citation_ids?: string[];
            /** Debate Round */
            debate_round?: number | null;
            /** Argument Id */
            argument_id?: string | null;
        };
        /**
         * CreateRunRequest
         * @description Investor onboarding payload for one recommendation run.
         */
        CreateRunRequest: {
            /**
             * As Of Date
             * Format: date
             */
            as_of_date?: string;
            questionnaire: components["schemas"]["QuestionnaireRequest"];
        };
        /**
         * DebateArgument
         * @description One argument presented during the debate.
         */
        DebateArgument: {
            /** Argument Id */
            argument_id: string;
            /** Round Number */
            round_number: number;
            /**
             * Agent
             * @enum {string}
             */
            agent: "macro" | "sector";
            /** Claim */
            claim: string;
            /** Supporting Reason */
            supporting_reason: string;
            /** Reply To Argument Id */
            reply_to_argument_id?: string | null;
            /** Evidence Source Ids */
            evidence_source_ids?: string[];
            /** Topic */
            topic?: ("Commercial Banks" | "Oil & Gas Exploration" | "Cement" | "Fertilizer" | "Technology & Communication" | "Textile") | "overall" | null;
            /** Stance */
            stance?: ("overweight" | "neutral" | "underweight" | "reduce" | "hold" | "increase") | null;
            /** Confidence Score */
            confidence_score?: string | null;
        };
        /**
         * DebateOutput
         * @description Final output from Debate Agent.
         */
        DebateOutput: {
            /**
             * Schema Version
             * @default 2.0
             */
            schema_version: string;
            /**
             * Status
             * @enum {string}
             */
            status: "success" | "partial" | "failed";
            /**
             * As Of Date
             * Format: date
             */
            as_of_date: string;
            /** Debate Summary */
            debate_summary: string;
            /** Arguments */
            arguments: components["schemas"]["DebateArgument"][];
            market_view: components["schemas"]["MarketView"];
            /**
             * Winning Agent
             * @enum {string}
             */
            winning_agent: "macro" | "sector" | "consensus" | "mixed";
            /** Unresolved Sectors */
            unresolved_sectors?: ("Commercial Banks" | "Oil & Gas Exploration" | "Cement" | "Fertilizer" | "Technology & Communication" | "Textile")[];
            /** Unresolved */
            unresolved?: components["schemas"]["UnresolvedProposition"][];
            /** Confidence Score */
            confidence_score: string;
            /** Source Citations */
            source_citations: components["schemas"]["SourceCitation"][];
            /** Warnings */
            warnings?: string[];
        };
        /** ExistingHoldingRequest */
        ExistingHoldingRequest: {
            /** Ticker */
            ticker: string;
            /** Quantity */
            quantity: number | string;
            /** Average Purchase Price Pkr */
            average_purchase_price_pkr?: number | string | null;
            /**
             * Must Keep
             * @default false
             */
            must_keep: boolean;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HealthResponse */
        HealthResponse: {
            /** Status */
            status: string;
            /**
             * Service
             * @default psx-advisor-api
             */
            service: string;
            /** Pipeline Configured */
            pipeline_configured: boolean;
        };
        /**
         * HoldingAction
         * @description Recommended action for an existing or proposed stock holding.
         */
        HoldingAction: {
            /** Ticker */
            ticker: string;
            /**
             * Action
             * @enum {string}
             */
            action: "buy" | "hold" | "reduce" | "sell";
            /** Current Quantity */
            current_quantity: string;
            /** Recommended Quantity */
            recommended_quantity: string;
            /** Rationale */
            rationale: string;
        };
        /**
         * MacroAgentOutput
         * @description Output from Macro Analysis Agent.
         */
        MacroAgentOutput: {
            /**
             * Schema Version
             * @default 2.0
             */
            schema_version: string;
            /**
             * Status
             * @enum {string}
             */
            status: "success" | "partial" | "failed";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /**
             * Macro Stance
             * @enum {string}
             */
            macro_stance: "hawkish" | "neutral" | "dovish";
            /** Key Findings */
            key_findings: components["schemas"]["MacroFinding"][];
            market_view: components["schemas"]["MarketView"];
            /** Confidence Score */
            confidence_score: string;
            /** Source Citations */
            source_citations: components["schemas"]["SourceCitation"][];
            /** Warnings */
            warnings?: string[];
        };
        /**
         * MacroFinding
         * @description An important conclusion from macroeconomic analysis.
         */
        MacroFinding: {
            /** Finding */
            finding: string;
            /**
             * Impact
             * @enum {string}
             */
            impact: "positive" | "negative" | "mixed" | "neutral";
            /** Explanation */
            explanation: string;
            /** Source Citation Ids */
            source_citation_ids: string[];
            /** Passage Ids */
            passage_ids?: string[];
        };
        /**
         * MarketView
         * @description Shared market proposition produced by Macro and Sector agents.
         */
        MarketView: {
            /**
             * Schema Version
             * @default 2.0
             */
            schema_version: string;
            /**
             * Universe Version
             * @default psx_v1
             * @constant
             */
            universe_version: "psx_v1";
            /** Sector Views */
            sector_views: components["schemas"]["SectorMarketView"][];
            overall_stock_view: components["schemas"]["OverallStockView"];
        };
        /**
         * OverallStockView
         * @description Overall view on the PSX stock market.
         */
        OverallStockView: {
            /**
             * View
             * @enum {string}
             */
            view: "reduce" | "hold" | "increase";
            /** Confidence Score */
            confidence_score: string;
            /** Source Citation Ids */
            source_citation_ids: string[];
        };
        /**
         * PortfolioConstructorOutput
         * @description Final portfolio recommendation.
         */
        PortfolioConstructorOutput: {
            /**
             * Schema Version
             * @default 2.0
             */
            schema_version: string;
            /**
             * Status
             * @enum {string}
             */
            status: "success" | "partial" | "failed";
            /**
             * As Of Date
             * Format: date
             */
            as_of_date: string;
            /**
             * Portfolio Mode
             * @enum {string}
             */
            portfolio_mode: "new" | "rebalance";
            /** Total Portfolio Value Pkr */
            total_portfolio_value_pkr: string;
            /** Allocations */
            allocations: components["schemas"]["AllocationLine"][];
            /** Holding Actions */
            holding_actions?: components["schemas"]["HoldingAction"][];
            constraints_applied: components["schemas"]["RiskConstraints"];
            metrics?: components["schemas"]["PortfolioMetrics"] | null;
            /** Debate Summary */
            debate_summary: string;
            /**
             * Winning Agent
             * @enum {string}
             */
            winning_agent: "macro" | "sector" | "consensus" | "mixed";
            /** Tie Breaker Triggered */
            tie_breaker_triggered: boolean;
            /** Tie Breaker Reason */
            tie_breaker_reason?: string | null;
            /** Unresolved Sectors Resolved */
            unresolved_sectors_resolved?: (("Commercial Banks" | "Oil & Gas Exploration" | "Cement" | "Fertilizer" | "Technology & Communication" | "Textile") | "overall")[];
            /** Confidence Score */
            confidence_score: string;
            /** Source Citations */
            source_citations?: components["schemas"]["SourceCitation"][];
            /** Audit Trail */
            audit_trail: components["schemas"]["AuditTrailEntry"][];
            /** Warnings */
            warnings?: string[];
        };
        /**
         * PortfolioMetrics
         * @description Quantitative portfolio metrics calculated in Python.
         */
        PortfolioMetrics: {
            /** Expected Return Pct */
            expected_return_pct?: string | null;
            /** Annualized Volatility Pct */
            annualized_volatility_pct?: string | null;
            /** Sharpe Ratio */
            sharpe_ratio?: string | null;
            /** Maximum Drawdown Pct */
            maximum_drawdown_pct?: string | null;
        };
        /** QuestionnaireRequest */
        QuestionnaireRequest: {
            /**
             * Risk Tolerance
             * @enum {string}
             */
            risk_tolerance: "low" | "medium" | "high";
            /**
             * Time Horizon
             * @enum {string}
             */
            time_horizon: "short" | "medium" | "long";
            /**
             * Investment Goal
             * @enum {string}
             */
            investment_goal: "capital_preservation" | "income" | "balanced_growth" | "capital_growth";
            /**
             * Investment Experience
             * @enum {string}
             */
            investment_experience: "beginner" | "intermediate" | "experienced";
            /** Maximum Acceptable Loss Pct */
            maximum_acceptable_loss_pct: number | string;
            /**
             * Liquidity Need
             * @enum {string}
             */
            liquidity_need: "low" | "medium" | "high";
            /**
             * Portfolio Mode
             * @enum {string}
             */
            portfolio_mode: "new" | "rebalance";
            /** Investable Capital Pkr */
            investable_capital_pkr: number | string;
            /** Existing Holdings */
            existing_holdings?: components["schemas"]["ExistingHoldingRequest"][];
            /**
             * Reaction To 20Pct Loss
             * @enum {string}
             */
            reaction_to_20pct_loss: "sell_all" | "sell_some" | "hold" | "buy_more";
        };
        /**
         * RiskConstraints
         * @description Derived constraints passed to portfolio construction.
         */
        RiskConstraints: {
            /**
             * Risk Level
             * @enum {string}
             */
            risk_level: "conservative" | "moderate" | "aggressive";
            /** Max Equity Pct */
            max_equity_pct: string;
            /** Min Liquidity Pct */
            min_liquidity_pct: string;
            /** Max Single Stock Pct */
            max_single_stock_pct: string;
            /** Max Sector Pct */
            max_sector_pct: string;
            /**
             * Time Horizon
             * @enum {string}
             */
            time_horizon: "short" | "medium" | "long";
            /** Behavioral Flags */
            behavioral_flags?: string[];
        };
        /**
         * RiskProfilerOutput
         * @description Output from Risk Profiler Agent.
         */
        RiskProfilerOutput: {
            /**
             * Schema Version
             * @default 2.0
             */
            schema_version: string;
            /**
             * Status
             * @enum {string}
             */
            status: "success" | "partial" | "failed";
            constraints: components["schemas"]["RiskConstraints"];
            /** Rationale */
            rationale: string;
            /** Warnings */
            warnings?: string[];
        };
        /**
         * RunMetadata
         * @description What is needed to reproduce the run (Rule 4).
         */
        RunMetadata: {
            /** Run Id */
            run_id: string;
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /**
             * Finished At
             * Format: date-time
             */
            finished_at: string;
            /** Git Sha */
            git_sha?: string | null;
            /** Universe Version */
            universe_version?: string | null;
            /** Component Versions */
            component_versions?: {
                [key: string]: string;
            };
        };
        /** RunResult */
        RunResult: {
            /**
             * Schema Version
             * @default 1.0
             */
            schema_version: string;
            /**
             * Status
             * @enum {string}
             */
            status: "succeeded" | "failed";
            /**
             * As Of Date
             * Format: date
             */
            as_of_date: string;
            metadata: components["schemas"]["RunMetadata"];
            /** Steps */
            steps: components["schemas"]["StepRecord"][];
            risk_profile?: components["schemas"]["RiskProfilerOutput"] | null;
            macro?: components["schemas"]["MacroAgentOutput"] | null;
            sector?: components["schemas"]["SectorAgentOutput"] | null;
            debate?: components["schemas"]["DebateOutput"] | null;
            portfolio?: components["schemas"]["PortfolioConstructorOutput"] | null;
            /** Failed Step */
            failed_step?: ("risk_profiler" | "macro" | "sector" | "debate" | "portfolio_constructor") | null;
            /** Error */
            error?: string | null;
        };
        /**
         * SectorAgentOutput
         * @description Output from Sector Analysis Agent.
         */
        SectorAgentOutput: {
            /**
             * Schema Version
             * @default 2.0
             */
            schema_version: string;
            /**
             * Status
             * @enum {string}
             */
            status: "success" | "partial" | "failed";
            /**
             * As Of Date
             * Format: date
             */
            as_of_date: string;
            market_view: components["schemas"]["MarketView"];
            /** Sentiment Summary */
            sentiment_summary: string;
            /** Confidence Score */
            confidence_score: string;
            /** Source Citations */
            source_citations: components["schemas"]["SourceCitation"][];
            /** Warnings */
            warnings?: string[];
        };
        /**
         * SectorMarketView
         * @description Comparable market view for one PSX sector.
         */
        SectorMarketView: {
            /**
             * Sector
             * @enum {string}
             */
            sector: "Commercial Banks" | "Oil & Gas Exploration" | "Cement" | "Fertilizer" | "Technology & Communication" | "Textile";
            /**
             * Stance
             * @enum {string}
             */
            stance: "overweight" | "neutral" | "underweight";
            /** Confidence Score */
            confidence_score: string;
            /** Source Citation Ids */
            source_citation_ids: string[];
        };
        /**
         * SidePosition
         * @description One side's final position on a proposition the debate left open.
         */
        SidePosition: {
            /**
             * Stance
             * @enum {string}
             */
            stance: "overweight" | "neutral" | "underweight" | "reduce" | "hold" | "increase";
            /** Confidence Score */
            confidence_score: string;
            /** Source Citation Ids */
            source_citation_ids: string[];
        };
        /**
         * SourceCitation
         * @description Reference to the source supporting a data point or finding.
         */
        SourceCitation: {
            /** Source Id */
            source_id: string;
            /** Source Name */
            source_name: string;
            /** Url */
            url?: string | null;
            /** Published At */
            published_at?: string | null;
            /**
             * Retrieved At
             * Format: date-time
             */
            retrieved_at: string;
        };
        /**
         * StepRecord
         * @description One pipeline step, for the live trace and the run inspector.
         */
        StepRecord: {
            /**
             * Step
             * @enum {string}
             */
            step: "risk_profiler" | "macro" | "sector" | "debate" | "portfolio_constructor";
            /**
             * Status
             * @enum {string}
             */
            status: "succeeded" | "failed" | "skipped";
            /** Started At */
            started_at?: string | null;
            /** Finished At */
            finished_at?: string | null;
            /** Error */
            error?: string | null;
        };
        /**
         * UnresolvedProposition
         * @description A sector or the overall view on which Macro and Sector still disagree
         *     after round 3. Quant's tie-breaker decides it (ADR-0006).
         */
        UnresolvedProposition: {
            /** Topic */
            topic: ("Commercial Banks" | "Oil & Gas Exploration" | "Cement" | "Fertilizer" | "Technology & Communication" | "Textile") | "overall";
            macro: components["schemas"]["SidePosition"];
            sector: components["schemas"]["SidePosition"];
        };
        /** ValidationError */
        ValidationError: {
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
            /** Input */
            input?: unknown;
            /** Context */
            ctx?: Record<string, never>;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
        };
    };
    create_run_api_v1_runs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}

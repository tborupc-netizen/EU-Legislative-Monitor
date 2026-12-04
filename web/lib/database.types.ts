export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[]

export type Database = {
  public: {
    Tables: {
      monitor_case_requests: {
        Row: {
          case_id: string | null
          created_at: string
          identifier: string
          label: string | null
          scheme: string
          status: string
          updated_at: string
          user_id: string
        }
        Insert: {
          case_id?: string | null
          created_at?: string
          identifier: string
          label?: string | null
          scheme: string
          status?: string
          updated_at?: string
          user_id: string
        }
        Update: {
          case_id?: string | null
          created_at?: string
          identifier?: string
          label?: string | null
          scheme?: string
          status?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "monitor_case_requests_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "monitor_case_requests_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_notification_settings: {
        Row: {
          email_enabled: boolean
          updated_at: string
          user_id: string
        }
        Insert: {
          email_enabled?: boolean
          updated_at?: string
          user_id?: string
        }
        Update: {
          email_enabled?: boolean
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      monitor_watches: {
        Row: {
          active: boolean
          case_id: string
          created_at: string
          email: boolean
          event_types: string[]
          label: string | null
          languages: string[]
          notify_after: number
          updated_at: string
          user_id: string
        }
        Insert: {
          active?: boolean
          case_id: string
          created_at?: string
          email?: boolean
          event_types?: string[]
          label?: string | null
          languages?: string[]
          notify_after?: number
          updated_at?: string
          user_id?: string
        }
        Update: {
          active?: boolean
          case_id?: string
          created_at?: string
          email?: boolean
          event_types?: string[]
          label?: string | null
          languages?: string[]
          notify_after?: number
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "monitor_watches_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "monitor_watches_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
    }
    Views: {
      monitor_access_history: {
        Row: {
          access: "public" | "partial" | "not_public" | "unknown" | null
          basis: string | null
          edition_id: string | null
          locator: string | null
          observed: string | null
          release_kind: string | null
          source: string | null
          strong: boolean | null
          url: string | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "access_observation_edition_id_fkey"
            columns: ["edition_id"]
            isOneToOne: false
            referencedRelation: "monitor_editions"
            referencedColumns: ["edition_id"]
          },
        ]
      }
      monitor_case_closures: {
        Row: {
          case_id: string | null
          finished_at: string | null
          requested_at: string | null
          status: string | null
        }
        Insert: {
          case_id?: string | null
          finished_at?: string | null
          requested_at?: string | null
          status?: string | null
        }
        Update: {
          case_id?: string | null
          finished_at?: string | null
          requested_at?: string | null
          status?: string | null
        }
        Relationships: []
      }
      monitor_case_editions: {
        Row: {
          case_id: string | null
          component: string | null
          has_published_file: boolean | null
          index_status: string | null
          language: string | null
          release_kind: string | null
          url: string | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_case_first_pages: {
        Row: {
          body: string | null
          case_id: string | null
          component: string | null
          language: string | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_cases: {
        Row: {
          case_id: string | null
          details: Json | null
          document_count: number | null
          identifiers: Json | null
          last_success: string | null
          observed_meetings: number | null
          short_title: string | null
          title: string | null
        }
        Insert: {
          case_id?: string | null
          details?: Json | null
          document_count?: never
          identifiers?: never
          last_success?: never
          observed_meetings?: never
          short_title?: string | null
          title?: string | null
        }
        Update: {
          case_id?: string | null
          details?: Json | null
          document_count?: never
          identifiers?: never
          last_success?: never
          observed_meetings?: never
          short_title?: string | null
          title?: string | null
        }
        Relationships: []
      }
      monitor_collection_status: {
        Row: {
          cases: number | null
          collection_run: number | null
          finished_at: string | null
          gaps: Json | null
          local_day: string | null
          problems: number | null
          production_run_id: number | null
          requests: Json | null
          started_at: string | null
          status: string | null
        }
        Insert: {
          cases?: never
          collection_run?: number | null
          finished_at?: string | null
          gaps?: never
          local_day?: string | null
          problems?: never
          production_run_id?: number | null
          requests?: never
          started_at?: string | null
          status?: string | null
        }
        Update: {
          cases?: never
          collection_run?: number | null
          finished_at?: string | null
          gaps?: never
          local_day?: string | null
          problems?: never
          production_run_id?: number | null
          requests?: never
          started_at?: string | null
          status?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "production_run_collection_run_fkey"
            columns: ["collection_run"]
            isOneToOne: false
            referencedRelation: "monitor_run_quality"
            referencedColumns: ["run_id"]
          },
        ]
      }
      monitor_documents: {
        Row: {
          base_id: string | null
          case_id: string | null
          latest_document_date: string | null
          number: number | null
          series: string | null
          version_count: number | null
          versions: string[] | null
          year: number | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_editions: {
        Row: {
          access: "public" | "partial" | "not_public" | "unknown" | null
          access_observed: string | null
          attempts: number | null
          byte_count: number | null
          component: string | null
          edition_id: string | null
          error_detail: string | null
          file_id: string | null
          has_published_file: boolean | null
          index_status: string | null
          language: string | null
          last_attempt: string | null
          observed_edition_access:
            | "public"
            | "partial"
            | "not_public"
            | "unknown"
            | null
          release_kind: string | null
          title: string | null
          url: string | null
          version_access: "public" | "partial" | "not_public" | "unknown" | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
        ]
      }
      monitor_evidence: {
        Row: {
          basis: string | null
          entity_key: string | null
          kind: string | null
          locator: string | null
          observed: string | null
          relation_id: string | null
          source: string | null
          url: string | null
        }
        Insert: {
          basis?: string | null
          entity_key?: string | null
          kind?: string | null
          locator?: string | null
          observed?: string | null
          relation_id?: string | null
          source?: string | null
          url?: string | null
        }
        Update: {
          basis?: string | null
          entity_key?: string | null
          kind?: string | null
          locator?: string | null
          observed?: string | null
          relation_id?: string | null
          source?: string | null
          url?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "source_observation_relation_id_fkey"
            columns: ["relation_id"]
            isOneToOne: false
            referencedRelation: "monitor_relation_evidence"
            referencedColumns: ["relation_id"]
          },
          {
            foreignKeyName: "source_observation_relation_id_fkey"
            columns: ["relation_id"]
            isOneToOne: false
            referencedRelation: "monitor_relations"
            referencedColumns: ["relation_id"]
          },
        ]
      }
      monitor_first_pages: {
        Row: {
          body: string | null
          component: string | null
          language: string | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "edition_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
        ]
      }
      monitor_history_status: {
        Row: {
          case_id: string | null
          complete: boolean | null
          complete_tasks: number | null
          failed_items: number | null
          incomplete_searches: number | null
          open_items: number | null
          open_searches: number | null
          searches_with_open_items: number | null
          source: string | null
          tasks: number | null
          updated: string | null
        }
        Relationships: [
          {
            foreignKeyName: "collection_queue_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "collection_queue_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_meeting_block_documents: {
        Row: {
          access: "public" | "partial" | "not_public" | "unknown" | null
          base_id: string | null
          block_id: string | null
          case_id: string | null
          document_confidence: "confirmed" | "probable" | "possible" | null
          meeting_confidence: "confirmed" | "probable" | "possible" | null
          meeting_date: string | null
          meeting_ids: string[] | null
          title: string | null
          version_id: string | null
          version_label: string | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_meeting_blocks: {
        Row: {
          block_id: string | null
          bodies: Json | null
          body_count: number | null
          case_id: string | null
          confidence: "confirmed" | "probable" | "possible" | null
          end_date: string | null
          has_cancelled: boolean | null
          meeting_date: string | null
          meeting_evidence: boolean | null
          meeting_ids: string[] | null
          registration_count: number | null
          timing: string | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_meeting_documents: {
        Row: {
          access: "public" | "partial" | "not_public" | "unknown" | null
          base_id: string | null
          case_id: string | null
          case_meeting_confidence: "confirmed" | "probable" | "possible" | null
          document_confidence: "confirmed" | "probable" | "possible" | null
          meeting_id: string | null
          title: string | null
          version_id: string | null
          version_label: string | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_duplicates"
            referencedColumns: ["duplicate_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_duplicates"
            referencedColumns: ["meeting_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_registrations"
            referencedColumns: ["meeting_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meetings"
            referencedColumns: ["meeting_id"]
          },
          {
            foreignKeyName: "version_base_id_fkey"
            columns: ["base_id"]
            isOneToOne: false
            referencedRelation: "monitor_documents"
            referencedColumns: ["base_id"]
          },
          {
            foreignKeyName: "version_base_id_fkey"
            columns: ["base_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["base_id"]
          },
          {
            foreignKeyName: "version_base_id_fkey"
            columns: ["base_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["base_id"]
          },
          {
            foreignKeyName: "version_base_id_fkey"
            columns: ["base_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["base_id"]
          },
        ]
      }
      monitor_meeting_duplicates: {
        Row: {
          basis: string | null
          case_id: string | null
          duplicate_id: string | null
          meeting_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_meeting_registrations: {
        Row: {
          agenda: string[] | null
          block_id: string | null
          body_family: string | null
          body_name: string | null
          case_id: string | null
          confidence: "confirmed" | "probable" | "possible" | null
          end_date: string | null
          event_id: string | null
          evidence_kind: string | null
          meeting_date: string | null
          meeting_id: string | null
          meeting_number: string | null
          moved_from: string[] | null
          source_url: string | null
          sources: string[] | null
          status: string | null
          timing: string | null
          title: string | null
        }
        Relationships: [
          {
            foreignKeyName: "meeting_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "monitor_procedure_events"
            referencedColumns: ["event_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_meetings: {
        Row: {
          body: string | null
          case_id: string | null
          confidence: "confirmed" | "probable" | "possible" | null
          details: Json | null
          event_id: string | null
          guid: string | null
          meeting_date: string | null
          meeting_id: string | null
          meeting_number: string | null
          source_url: string | null
          status: string | null
          timing: string | null
          title: string | null
        }
        Relationships: [
          {
            foreignKeyName: "meeting_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "monitor_procedure_events"
            referencedColumns: ["event_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_my_cases: {
        Row: {
          active: boolean | null
          case_id: string | null
          details: Json | null
          document_count: number | null
          event_types: string[] | null
          identifiers: Json | null
          label: string | null
          languages: string[] | null
          last_success: string | null
          observed_meetings: number | null
          short_title: string | null
          title: string | null
        }
        Relationships: []
      }
      monitor_my_notifications: {
        Row: {
          created_at: string | null
          digest_day: string | null
          notification_id: number | null
          sent_at: string | null
          status: string | null
          subject: string | null
        }
        Insert: {
          created_at?: string | null
          digest_day?: string | null
          notification_id?: number | null
          sent_at?: string | null
          status?: string | null
          subject?: string | null
        }
        Update: {
          created_at?: string | null
          digest_day?: string | null
          notification_id?: number | null
          sent_at?: string | null
          status?: string | null
          subject?: string | null
        }
        Relationships: []
      }
      monitor_my_requests: {
        Row: {
          case_id: string | null
          case_short_title: string | null
          case_title: string | null
          created_at: string | null
          identifier: string | null
          label: string | null
          scheme: string | null
          status: string | null
          updated_at: string | null
        }
        Relationships: [
          {
            foreignKeyName: "monitor_case_requests_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "monitor_case_requests_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_next_meetings: {
        Row: {
          block_id: string | null
          bodies: Json | null
          case_id: string | null
          end_date: string | null
          meeting_date: string | null
          meeting_evidence: boolean | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_procedure_events: {
        Row: {
          case_id: string | null
          details: Json | null
          event_date: string | null
          event_id: string | null
          event_type: string | null
          title: string | null
          versions: string[] | null
        }
        Insert: {
          case_id?: string | null
          details?: Json | null
          event_date?: string | null
          event_id?: string | null
          event_type?: string | null
          title?: string | null
          versions?: never
        }
        Update: {
          case_id?: string | null
          details?: Json | null
          event_date?: string | null
          event_id?: string | null
          event_type?: string | null
          title?: string | null
          versions?: never
        }
        Relationships: [
          {
            foreignKeyName: "procedure_event_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "procedure_event_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_recent_changes: {
        Row: {
          case_id: string | null
          event_type: string | null
          new_value: Json | null
          observed: string | null
          old_value: Json | null
          source_row: number | null
          subject_key: string | null
        }
        Relationships: []
      }
      monitor_relation_evidence: {
        Row: {
          basis: string | null
          kind: string | null
          locator: string | null
          observed: string | null
          relation_id: string | null
          source: string | null
          url: string | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
        ]
      }
      monitor_relations: {
        Row: {
          accepted: boolean | null
          automatic_confidence: "confirmed" | "probable" | "possible" | null
          case_id: string | null
          confidence: "confirmed" | "probable" | "possible" | null
          decision: "approved" | "rejected" | "reset" | null
          event_id: string | null
          kind: string | null
          meeting_id: string | null
          related_version: string | null
          relation_id: string | null
          reviewed_at: string | null
          target_uri: string | null
          version_id: string | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "monitor_procedure_events"
            referencedColumns: ["event_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_duplicates"
            referencedColumns: ["duplicate_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_duplicates"
            referencedColumns: ["meeting_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_registrations"
            referencedColumns: ["meeting_id"]
          },
          {
            foreignKeyName: "relation_meeting_id_fkey"
            columns: ["meeting_id"]
            isOneToOne: false
            referencedRelation: "monitor_meetings"
            referencedColumns: ["meeting_id"]
          },
          {
            foreignKeyName: "relation_related_version_fkey"
            columns: ["related_version"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_related_version_fkey"
            columns: ["related_version"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_related_version_fkey"
            columns: ["related_version"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_related_version_fkey"
            columns: ["related_version"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_block_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_meeting_documents"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_unlinked_versions"
            referencedColumns: ["version_id"]
          },
          {
            foreignKeyName: "relation_version_id_fkey"
            columns: ["version_id"]
            isOneToOne: false
            referencedRelation: "monitor_versions"
            referencedColumns: ["version_id"]
          },
        ]
      }
      monitor_run_quality: {
        Row: {
          complete: boolean | null
          gaps: string[] | null
          measurement_day: string | null
          observed: string | null
          run_id: number | null
        }
        Insert: {
          complete?: boolean | null
          gaps?: string[] | null
          measurement_day?: string | null
          observed?: string | null
          run_id?: number | null
        }
        Update: {
          complete?: boolean | null
          gaps?: string[] | null
          measurement_day?: string | null
          observed?: string | null
          run_id?: number | null
        }
        Relationships: []
      }
      monitor_source_coverage: {
        Row: {
          case_id: string | null
          last_attempt: string | null
          last_problem: string | null
          last_success: string | null
          latest_outcome: string | null
          observed_bases: number | null
          observed_versions: number | null
          source: string | null
        }
        Relationships: []
      }
      monitor_source_files: {
        Row: {
          entity_key: string | null
          language: string | null
          observed: string | null
          source_page: string | null
          url: string | null
          version_id: string | null
        }
        Relationships: []
      }
      monitor_unlinked_versions: {
        Row: {
          access: "public" | "partial" | "not_public" | "unknown" | null
          access_observed: string | null
          base_id: string | null
          case_id: string | null
          category: string | null
          confidence: "confirmed" | "probable" | "possible" | null
          document_date: string | null
          number: number | null
          series: string | null
          source_url: string | null
          title: string | null
          version_id: string | null
          version_label: string | null
          year: number | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
      monitor_versions: {
        Row: {
          access: "public" | "partial" | "not_public" | "unknown" | null
          access_observed: string | null
          base_id: string | null
          case_id: string | null
          category: string | null
          confidence: "confirmed" | "probable" | "possible" | null
          document_date: string | null
          markings: string[] | null
          number: number | null
          series: string | null
          source_url: string | null
          subject_label: string | null
          title: string | null
          version_id: string | null
          version_label: string | null
          year: number | null
        }
        Relationships: [
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_cases"
            referencedColumns: ["case_id"]
          },
          {
            foreignKeyName: "relation_case_id_fkey"
            columns: ["case_id"]
            isOneToOne: false
            referencedRelation: "monitor_my_cases"
            referencedColumns: ["case_id"]
          },
        ]
      }
    }
    Functions: {
      monitor_can_review: { Args: never; Returns: boolean }
      monitor_cancel_request: {
        Args: { p_identifier: string }
        Returns: string
      }
      monitor_case_followed_by_others: {
        Args: { p_case: string }
        Returns: boolean
      }
      monitor_close_case: {
        Args: { p_case: string; p_confirmation: string }
        Returns: string
      }
      monitor_follow_or_request: {
        Args: { p_identifier: string; p_label?: string }
        Returns: string
      }
      monitor_retry_request: { Args: { p_identifier: string }; Returns: string }
      monitor_review_relation: {
        Args: { p_decision: string; p_reason: string; p_relation_id: string }
        Returns: undefined
      }
      monitor_search: {
        Args: {
          p_access?: string
          p_base_id?: string
          p_case?: string
          p_date_from?: string
          p_date_to?: string
          p_document_type?: string
          p_hit_offset?: number
          p_hits_per_document?: number
          p_language?: string
          p_limit?: number
          p_meeting?: string
          p_offset?: number
          p_query: string
        }
        Returns: {
          base_id: string
          hit_count: number
          hits: Json
        }[]
      }
      monitor_storage_usage: {
        Args: never
        Returns: {
          bytes: number
          schema_name: string
          table_name: string
        }[]
      }
    }
    Enums: {
      [_ in never]: never
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
}

type DatabaseWithoutInternals = Omit<Database, "__InternalSupabase">

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] &
        DefaultSchema["Views"])
    ? (DefaultSchema["Tables"] &
        DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
        Row: infer R
      }
      ? R
      : never
    : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Insert: infer I
      }
      ? I
      : never
    : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Update: infer U
      }
      ? U
      : never
    : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never = never,
> = DefaultSchemaEnumNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
    ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
    : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never = never,
> = PublicCompositeTypeNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
    ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
    : never

export const Constants = {
  public: {
    Enums: {},
  },
} as const


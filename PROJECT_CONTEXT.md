# Inquire

## Vision

Inquire is an enterprise AI data access platform that enables organizations to interact with relational databases using natural language.

## Core Principles

- Database agnostic
- Secure by default
- Human approval before destructive queries
- AI generates SQL only
- Validation and execution are deterministic

## Tech Stack

Frontend
- React
- TypeScript
- Vite
- Tailwind CSS
- shadcn/ui

Backend
- FastAPI
- SQLAlchemy
- PostgreSQL
- Alembic

## Architecture

Frontend
↓
FastAPI
↓
Schema Discovery
↓
Prompt Builder
↓
LLM
↓
SQL Validation
↓
Execution
↓
Database
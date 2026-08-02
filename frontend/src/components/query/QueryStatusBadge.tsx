import React from 'react';
import type { QueryStatus, RiskLevel } from '../../types';
import { Badge } from '../ui/Badge';

export interface QueryStatusBadgeProps {
  status: QueryStatus;
  size?: 'sm' | 'md';
}

export const QueryStatusBadge: React.FC<QueryStatusBadgeProps> = ({ status, size = 'md' }) => {
  switch (status) {
    case 'generating':
      return <Badge variant="cyan" size={size} pulse>Generating SQL...</Badge>;
    case 'validating':
      return <Badge variant="amber" size={size} pulse>Validating Schema</Badge>;
    case 'blocked':
      return <Badge variant="rose" size={size}>Blocked</Badge>;
    case 'awaiting_confirmation':
      return <Badge variant="amber" size={size} pulse>Awaiting Confirmation</Badge>;
    case 'executing':
      return <Badge variant="indigo" size={size} pulse>Executing Query...</Badge>;
    case 'completed':
      return <Badge variant="emerald" size={size}>Completed</Badge>;
    case 'failed':
      return <Badge variant="rose" size={size}>Execution Failed</Badge>;
    default:
      return <Badge variant="slate" size={size}>{status}</Badge>;
  }
};

export interface RiskBadgeProps {
  riskLevel: RiskLevel;
  size?: 'sm' | 'md';
}

export const RiskBadge: React.FC<RiskBadgeProps> = ({ riskLevel, size = 'md' }) => {
  switch (riskLevel) {
    case 'LOW':
      return <Badge variant="emerald" size={size}>🟢 LOW RISK</Badge>;
    case 'MEDIUM':
      return <Badge variant="amber" size={size}>🟡 MEDIUM RISK</Badge>;
    case 'HIGH':
      return <Badge variant="rose" size={size}>🔴 HIGH RISK</Badge>;
    case 'CRITICAL':
      return <Badge variant="rose" size={size} pulse>⚠️ CRITICAL RISK</Badge>;
    default:
      return <Badge variant="slate" size={size}>{riskLevel}</Badge>;
  }
};

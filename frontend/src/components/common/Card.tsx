import React from 'react';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
  variant?: 'glass' | 'solid' | 'outline';
  hoverEffect?: boolean;
  className?: string;
}

export const Card: React.FC<CardProps> = ({
  children,
  variant = 'glass',
  hoverEffect = false,
  className = '',
  ...props
}) => {
  const variantStyles = {
    glass: 'bg-white border border-slate-200 shadow-sm dark:bg-zinc-900 dark:border-zinc-800',
    solid: 'bg-slate-50 border border-slate-200 shadow-sm dark:bg-zinc-800 dark:border-zinc-700',
    outline: 'bg-transparent border border-slate-200 dark:border-zinc-800',
  };

  const hoverStyle = hoverEffect
    ? 'hover:border-cyan-400 hover:shadow-md transition-all duration-300 dark:hover:border-cyan-600'
    : '';

  return (
    <div
      className={`rounded-xl p-5 ${variantStyles[variant]} ${hoverStyle} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
};

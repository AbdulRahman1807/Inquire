import React from 'react';
import { SparklesIcon } from '../common/Icons';

export interface TypingAnimationProps {
  stageText?: string;
}

export const TypingAnimation: React.FC<TypingAnimationProps> = ({
  stageText = 'Analyzing database schema & generating SQL query...',
}) => {
  return (
    <div className="flex items-center space-x-3 bg-white border border-slate-200 rounded-2xl p-4 max-w-md shadow-sm animate-pulse dark:bg-zinc-900 dark:border-zinc-800">
      <div className="w-8 h-8 rounded-full bg-cyan-50 border border-cyan-200 flex items-center justify-center text-cyan-600 shrink-0 dark:bg-cyan-500/10 dark:border-cyan-500/20 dark:text-cyan-400">
        <SparklesIcon size={16} className="animate-spin" />
      </div>
      <div className="flex-1">
        <p className="text-xs font-medium text-cyan-700 dark:text-cyan-400">{stageText}</p>
        <div className="flex items-center space-x-1.5 mt-2">
          <div className="w-2 h-2 rounded-full bg-cyan-500 animate-bounce dark:bg-cyan-400" style={{ animationDelay: '0ms' }} />
          <div className="w-2 h-2 rounded-full bg-cyan-500 animate-bounce dark:bg-cyan-400" style={{ animationDelay: '150ms' }} />
          <div className="w-2 h-2 rounded-full bg-cyan-500 animate-bounce dark:bg-cyan-400" style={{ animationDelay: '300ms' }} />
        </div>
      </div>
    </div>
  );
};

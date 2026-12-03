"use client";

import { useRef, useState } from "react";
import { UploadCloud } from "lucide-react";
import { cn } from "@/lib/utils";

interface FileDropzoneProps {
  accept: string;
  title: string;
  subtitle: string;
  helper: string;
  onFileSelected: (file: File) => void;
  icon?: React.ReactNode;
}

export function FileDropzone({
  accept,
  title,
  subtitle,
  helper,
  onFileSelected,
  icon,
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);

  const handleFiles = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    onFileSelected(files[0]);
  };

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          inputRef.current?.click();
        }
      }}
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        handleFiles(e.dataTransfer.files);
      }}
      className={cn(
        "group flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed px-6 py-10 text-center transition-colors duration-150",
        isDragging
          ? "border-primary bg-primary/[0.08]"
          : "border-zinc-700/80 bg-background/50 hover:border-zinc-500 hover:bg-accent/30"
      )}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        className="hidden"
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = "";
        }}
      />
      <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-border bg-secondary/80 text-muted-foreground transition-colors group-hover:border-primary/40 group-hover:text-primary">
        {icon ?? <UploadCloud className="h-5 w-5" />}
      </div>
      <p className="mt-4 text-sm font-medium text-foreground">{title}</p>
      <p className="mt-1 text-xs text-muted-foreground">{subtitle}</p>
      <p className="mt-3 font-mono text-[11px] text-muted-foreground/75">
        {helper}
      </p>
    </div>
  );
}

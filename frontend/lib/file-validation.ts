import type { AcceptedFileType } from "./types";

export const ACCEPTED_EXTENSIONS_LABEL =
  "PDF, JPG, PNG, TIFF, XLSX, XLS, CSV";

/** Matches the backend limit in backend/app/config.py. */
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

export const FILE_INPUT_ACCEPT =
  ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv";

const EXTENSION_TO_TYPE: Record<string, AcceptedFileType> = {
  pdf: "PDF",
  jpg: "JPG",
  jpeg: "JPG",
  png: "PNG",
  tif: "TIFF",
  tiff: "TIFF",
  xlsx: "XLSX",
  xls: "XLS",
  csv: "CSV",
};

export interface FileValidationResult {
  valid: boolean;
  fileType: AcceptedFileType | null;
  error: string | null;
}

export function validateUploadFile(file: File): FileValidationResult {
  const parts = file.name.split(".");
  const ext = parts.length > 1 ? parts.pop()?.toLowerCase() ?? "" : "";
  const matchedType = EXTENSION_TO_TYPE[ext];

  if (!matchedType) {
    return {
      valid: false,
      fileType: null,
      error: `"${file.name}" is not supported. Accepted file types: ${ACCEPTED_EXTENSIONS_LABEL}.`,
    };
  }

  if (file.size === 0) {
    return { valid: false, fileType: null, error: `"${file.name}" is empty.` };
  }

  if (file.size > MAX_UPLOAD_BYTES) {
    return {
      valid: false,
      fileType: null,
      error: `"${file.name}" is larger than the 20 MB upload limit.`,
    };
  }

  return {
    valid: true,
    fileType: matchedType,
    error: null,
  };
}

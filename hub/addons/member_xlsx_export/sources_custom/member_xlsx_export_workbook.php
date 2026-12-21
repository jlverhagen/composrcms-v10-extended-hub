<?php
// Writer only. Keep every cell literal, including formula-looking text.
namespace Extended\MemberXlsx;

use RuntimeException;
use ZipArchive;

final class Workbook
{
    private const MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
    private const DOC = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
    private const REL = 'http://schemas.openxmlformats.org/package/2006/relationships';
    private const TYPES = 'http://schemas.openxmlformats.org/package/2006/content-types';
    private const MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.';
    private const SHEET = 'xl/worksheets/sheet1.xml';
    private const PART = 33554432;
    private const ROWS = 100000;
    private const COLUMNS = 256;
    private const ROW_BYTES = 1048576;
    private const CELL_BYTES = 32767;

    private static function check(bool $condition, string $reason): void
    {
        if (!$condition) {
            throw new RuntimeException($reason);
        }
    }

    private static function column(int $i): string
    {
        return ($i >= 26 ? chr(64 + intdiv($i, 26)) : '') . chr(65 + $i % 26);
    }

    private static function put($file, string $data): void
    {
        self::check(fwrite($file, $data) === strlen($data), 'Incomplete spool write');
    }

    /** Emit text-only cells, including formula-looking values. Caller owns the output stream. */
    public static function write(iterable $rows, $output): void
    {
        $sheet = Scratch::stream();
        $archive = Scratch::stream();
        self::check($sheet !== false && $archive !== false, 'Spool unavailable');
        $zip = new ZipArchive();
        try {
            self::put($sheet, '<worksheet xmlns="' . self::MAIN . '"><sheetData>');
            $r = $cells = 0;
            foreach ($rows as $row) {
                self::check(is_array($row) && ++$r <= self::ROWS && count($row) <= self::COLUMNS, 'Row limit');
                self::put($sheet, '<row r="' . $r . '">');
                $i = $size = 0;
                foreach ($row as $s) {
                    self::check(is_scalar($s) || $s === null, 'Expected scalar');
                    $s = (string)$s;
                    $size += strlen($s);
                    self::check(++$cells <= 1000000 && strlen($s) <= self::CELL_BYTES && $size <= self::ROW_BYTES, 'Value limit');
                    self::check(preg_match('/[\x00-\x08\x0b\x0c\x0e-\x1f\x{fffe}\x{ffff}]|_x[0-9a-f]{4}_/iu', $s) === 0, 'Unsupported text or XML escape');
                    $s = str_replace("\r", '&#13;', htmlspecialchars($s, ENT_XML1 | ENT_NOQUOTES, 'UTF-8'));
                    self::put($sheet, '<c r="' . self::column($i++) . $r . '" t="inlineStr"><is><t xml:space="preserve">' . $s . '</t></is></c>');
                }
                self::put($sheet, '</row>');
                self::check(ftell($sheet) <= self::PART - 32, 'Worksheet size limit');
            }
            self::put($sheet, '</sheetData></worksheet>');
            self::check(fflush($sheet), 'Spool flush failed');
            $name = stream_get_meta_data($archive)['uri'];
            self::check($zip->open($name, ZipArchive::OVERWRITE) === true, 'ZIP creation failed');
            $parts = [
                '[Content_Types].xml' => '<Types xmlns="' . self::TYPES . '"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="' . self::MIME . 'sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="' . self::MIME . 'worksheet+xml"/></Types>',
                '_rels/.rels' => '<Relationships xmlns="' . self::REL . '"><Relationship Id="rId1" Type="' . self::DOC . '/officeDocument" Target="xl/workbook.xml"/></Relationships>',
                'xl/workbook.xml' => '<workbook xmlns="' . self::MAIN . '" xmlns:r="' . self::DOC . '"><sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>',
                'xl/_rels/workbook.xml.rels' => '<Relationships xmlns="' . self::REL . '"><Relationship Id="rId1" Type="' . self::DOC . '/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
            ];
            foreach ($parts as $part => $xml) {
                self::check($zip->addFromString($part, $xml), 'ZIP metadata failed');
            }
            self::check($zip->addFile(stream_get_meta_data($sheet)['uri'], self::SHEET) && $zip->close(), 'ZIP finalization failed');
            // libzip may replace the temporary inode when committing.
            $in = fopen($name, 'rb');
            self::check($in !== false, 'ZIP reopen failed');
            try {
                $size = fstat($in)['size'];
                self::check($size > 0 && stream_copy_to_stream($in, $output) === $size, 'Short workbook output');
            } finally {
                fclose($in);
            }
        } finally {
            unset($zip);
            fclose($sheet);
            fclose($archive);
        }
    }
}

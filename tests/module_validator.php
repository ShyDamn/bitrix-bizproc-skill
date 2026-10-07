<?php
// Read-only adapter: loads just the module's codec and validator, not a portal.
$module = rtrim($argv[1] ?? '', '/\\');
if ($module === '' || !is_file($module . '/lib/Validator.php')) {
    fwrite(STDERR, "usage: php module_validator.php MODULE_DIR [CASES_JSON]\n");
    exit(2);
}
require $module . '/lib/Codec.php';
require $module . '/lib/Validator.php';
$arModuleVersion = [];
require $module . '/install/version.php';
$cases = json_decode(file_get_contents($argv[2] ?? 'php://stdin'), true, 512, JSON_THROW_ON_ERROR);
$results = [];
foreach ($cases as $case) {
    $tpl = $case['template'];
    $report = (new Synapsea\BpAgent\Validator($tpl['TEMPLATE'], $tpl['VARIABLES'], $tpl['CONSTANTS'], $tpl['PARAMETERS']))->run();
    $findings = [];
    foreach (['errors' => 'error', 'warnings' => 'warning'] as $group => $level) {
        foreach ($report[$group] as $item) {
            $path = $item['path'] ?? '';
            // PHP includes /0 for the root; the file validator starts at ''.
            if ($path === '/0' || str_starts_with($path, '/0/')) {
                $path = substr($path, 2);
            }
            $findings[] = ['level' => $level, 'code' => $item['code'], 'path' => $path];
        }
    }
    $results[$case['name']] = $findings;
}
echo json_encode(['module_version' => $arModuleVersion['VERSION'], 'results' => $results], JSON_THROW_ON_ERROR | JSON_PRETTY_PRINT), "\n";

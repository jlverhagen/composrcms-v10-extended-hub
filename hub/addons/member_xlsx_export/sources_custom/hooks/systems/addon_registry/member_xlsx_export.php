<?php
class Hook_addon_registry_member_xlsx_export
{
    public function get_chmod_array($runtime = false) { return array(); }
    public function get_version() { return cms_version_number(); }
    public function get_description() { return 'Export member IDs and usernames to XLSX'; }
    public function get_applicable_tutorials() { return array(); }
    public function get_dependencies() { return array(); }
    public function get_default_icon() { return 'addon_type/third_party'; }
    public function finalise_registration(array $paths)
    {
        require_once get_file_base() . '/sources_custom/member_xlsx_export_recovery.php';
        \Extended\MemberXlsx\Recovery::finish(2, $paths);
    }

    public function get_file_list() { return array('sources_custom/hooks/systems/addon_registry/member_xlsx_export.php', 'sources_custom/member_xlsx_export_workbook.php', 'sources_custom/member_xlsx_export_adapter.php', 'sources_custom/hooks/systems/tasks/member_xlsx_export.php', 'adminzone/pages/modules_custom/admin_member_xlsx_export.php', 'sources_custom/member_xlsx_export_recovery.php', 'sources_custom/member_xlsx_export_scratch.php', 'sources_custom/hooks/systems/cron/member_xlsx_export.php'); }
}

const SENTENCES = {
  joined: ({ who }) => `${who} joined as a guest`,
  account_created: ({ who, detail }) => `${who} created an account${detail ? ` (${detail})` : ''}`,
  signed_in: ({ who }) => `${who} signed in`,
  sign_in_failed: ({ whom }) => `Someone tried to sign in as ${whom} with a wrong password`,
  signed_out: ({ who }) => `${who} signed out`,
  password_changed: ({ who }) => `${who} changed their password`,
  password_reset: ({ who, whom }) => `${who} reset the password of ${whom}`,
  member_kicked: ({ who, whom }) => `${who} removed ${whom}`,
  member_banned: ({ who, whom, detail }) => `${who} banned ${whom}${detail ? `: ${detail}` : ''}`,
  member_unbanned: ({ who, whom }) => `${who} lifted the ban of ${whom}`,
  member_roles_set: ({ who, whom, detail }) => `${who} set the roles of ${whom} to ${detail}`,
  role_created: ({ who, detail }) => `${who} created the role ${detail}`,
  role_updated: ({ who, detail }) => `${who} changed the role ${detail}`,
  role_deleted: ({ who, detail }) => `${who} deleted the role ${detail}`,
  roles_arranged: ({ who }) => `${who} changed the order of the roles`,
  channel_created: ({ who, detail }) => `${who} created the channel ${detail}`,
  channel_updated: ({ who, detail }) => `${who} changed the channel ${detail}`,
  channel_deleted: ({ who, detail }) => `${who} deleted the channel ${detail}`,
  category_created: ({ who, detail }) => `${who} created the category ${detail}`,
  category_updated: ({ who, detail }) => `${who} renamed a category to ${detail}`,
  category_deleted: ({ who, detail }) => `${who} deleted the category ${detail}`,
  invite_created: ({ who }) => `${who} created an invite`,
  invite_deleted: ({ who, whom }) => `${who} deleted an invite of ${whom}`,
  message_removed: ({ who, whom, detail }) => `${who} deleted a message of ${whom} in ${detail}`,
  settings_changed: ({ who }) => `${who} changed the server's settings`,
};

/**
 * Say in a sentence what an entry of the activity log is about.
 *
 * @param {{ action: string, actor?: any, target?: any, detail?: string | null }} entry
 */
export function describeActivity({ action, actor, target, detail }) {
  const names = { who: actor?.username ?? 'Someone', whom: target?.username ?? 'someone', detail };
  // A newer server can know actions that this app does not.
  return SENTENCES[action]?.(names) ?? `${names.who}: ${action.replaceAll('_', ' ')}`;
}

export const KNOWN_ACTIONS = Object.keys(SENTENCES);

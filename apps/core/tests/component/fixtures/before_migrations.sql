-- Written by the last version without migrations, plus one message with a file.
CREATE TABLE users (
	id INTEGER NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	hashed_password VARCHAR(128), 
	pfp_hash VARCHAR(64), 
	is_anonymous BOOLEAN NOT NULL, 
	is_superadmin BOOLEAN NOT NULL, 
	role VARCHAR(9) NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE rooms (
	id INTEGER NOT NULL, 
	name VARCHAR(50) NOT NULL, 
	description VARCHAR(200), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE uploads (
	id INTEGER NOT NULL, 
	original_filename VARCHAR(255) NOT NULL, 
	extension VARCHAR(20) NOT NULL, 
	mime_type VARCHAR(120) NOT NULL, 
	size_bytes BIGINT NOT NULL, 
	hash_id VARCHAR(64) NOT NULL, 
	storage_backend VARCHAR(20) NOT NULL, 
	storage_path TEXT NOT NULL, 
	file_sha256 VARCHAR(64) NOT NULL, 
	thumbnails_ready BOOLEAN NOT NULL, 
	thumbnail_sha256_sm VARCHAR(64), 
	thumbnail_sha256_md VARCHAR(64), 
	thumbnail_sha256_lg VARCHAR(64), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE messages (
	id INTEGER NOT NULL, 
	content TEXT NOT NULL, 
	sender_id INTEGER NOT NULL, 
	room_id INTEGER NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sender_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(room_id) REFERENCES rooms (id) ON DELETE CASCADE
);
CREATE TABLE direct_messages (
	id INTEGER NOT NULL, 
	content TEXT NOT NULL, 
	sender_id INTEGER NOT NULL, 
	recipient_id INTEGER NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sender_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(recipient_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE attachments (
	id INTEGER NOT NULL, 
	message_id INTEGER NOT NULL, 
	upload_id INTEGER NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(message_id) REFERENCES messages (id) ON DELETE CASCADE, 
	FOREIGN KEY(upload_id) REFERENCES uploads (id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX ix_users_username ON users (username);
CREATE INDEX ix_users_id ON users (id);
CREATE INDEX ix_rooms_id ON rooms (id);
CREATE UNIQUE INDEX ix_rooms_name ON rooms (name);
CREATE UNIQUE INDEX ix_uploads_hash_id ON uploads (hash_id);
CREATE INDEX ix_uploads_id ON uploads (id);
CREATE INDEX ix_messages_id ON messages (id);
CREATE INDEX ix_direct_messages_sender_id ON direct_messages (sender_id);
CREATE INDEX ix_dm_conversation ON direct_messages (sender_id, recipient_id);
CREATE INDEX ix_direct_messages_recipient_id ON direct_messages (recipient_id);
CREATE INDEX ix_direct_messages_id ON direct_messages (id);
CREATE INDEX ix_attachments_id ON attachments (id);
INSERT INTO users (id, username, is_anonymous, is_superadmin, role) VALUES (1, 'old-guest', 1, 0, 'normal');
INSERT INTO rooms (id, name) VALUES (1, 'public'), (2, 'admins'), (3, 'moderators');
INSERT INTO messages (id, content, sender_id, room_id) VALUES (1, 'from before', 1, 1);
INSERT INTO uploads (id, original_filename, extension, mime_type, size_bytes, hash_id, storage_backend, storage_path, file_sha256, thumbnails_ready)
VALUES (1, 'old.txt', 'txt', 'text/plain', 3, 'abc', 'local', 'blobs/sha256/ab/c/abc', 'abc', 1);
INSERT INTO attachments (id, message_id, upload_id, filename) VALUES (1, 1, 1, 'old.txt');
